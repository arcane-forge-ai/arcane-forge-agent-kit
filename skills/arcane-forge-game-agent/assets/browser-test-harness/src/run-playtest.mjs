import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { createWriteStream } from 'node:fs';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import http from 'node:http';
import https from 'node:https';
import path from 'node:path';
import process from 'node:process';
import { analyzeCanvas, getCanvasPixelSummary } from './checks/canvas.mjs';
import { analyzeGeometry } from './checks/geometry.mjs';
import { analyzeRuntime } from './checks/runtime.mjs';
import { createVisualReviewPrompt } from './checks/visual-review.mjs';
import { phaserRuntimeBridgeSource } from './adapters/phaser-runtime-bridge-template.js';
import { writeHtmlReport } from './report-html.mjs';

const VIDEO_EXTENSIONS = ['.webm', '.mp4', '.mov'];

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index++) {
    const arg = argv[index];
    if (!arg.startsWith('--')) continue;
    const key = arg.slice(2);
    const next = argv[index + 1];
    if (!next || next.startsWith('--')) {
      args[key] = true;
    } else {
      args[key] = next;
      index++;
    }
  }
  return args;
}

function timestamp() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function httpReady(url) {
  return new Promise((resolve) => {
    const transport = new URL(url).protocol === 'https:' ? https : http;
    const request = transport.get(url, (response) => {
      response.resume();
      resolve(response.statusCode >= 200 && response.statusCode < 500);
    });
    request.on('error', () => resolve(false));
    request.setTimeout(1200, () => {
      request.destroy();
      resolve(false);
    });
  });
}

async function waitForHttp(url, assertRunning, timeoutMs = 30000) {
  const startedAt = Date.now();
  while (Date.now() - startedAt < timeoutMs) {
    assertRunning();
    const ok = await httpReady(url);
    assertRunning();
    if (ok) return;
    await delay(400);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function startServer(config, gameRoot, logFile) {
  if (!config.server?.enabled) return null;
  const url = config.server.url || config.targetUrl;
  if (await httpReady(url)) {
    throw new Error(`A server is already responding at ${url}. Choose a free port, or set server.enabled to false to test an intentionally existing server.`);
  }
  const stream = createWriteStream(logFile, { flags: 'a' });
  const child = spawn(config.server.command, config.server.args || [], {
    cwd: gameRoot,
    stdio: ['ignore', 'pipe', 'pipe']
  });
  child.stdout.pipe(stream);
  child.stderr.pipe(stream);
  let spawnError = null;
  child.on('error', (error) => { spawnError = error; });
  const assertRunning = () => {
    if (spawnError) throw new Error(`Dev server could not start: ${spawnError.message}`);
    if (child.exitCode !== null || child.signalCode !== null) {
      throw new Error(`Dev server exited before becoming ready (code ${child.exitCode}, signal ${child.signalCode}); inspect ${logFile}`);
    }
  };
  const server = {
    child,
    stop: async () => {
      if (spawnError || child.exitCode !== null || child.signalCode !== null) {
        stream.end();
        return;
      }
      child.kill('SIGTERM');
      await new Promise((resolve) => {
        const timer = setTimeout(() => {
          if (child.exitCode === null) child.kill('SIGKILL');
          resolve();
        }, 2500);
        child.once('exit', () => {
          clearTimeout(timer);
          resolve();
        });
      });
      stream.end();
    }
  };
  try {
    await waitForHttp(url, assertRunning);
    return server;
  } catch (error) {
    await server.stop();
    throw error;
  }
}

async function writeJson(filePath, data) {
  await writeFile(filePath, `${JSON.stringify(data, null, 2)}\n`);
}

async function listArtifactFiles(runDir, folder, extensions) {
  try {
    const files = await readdir(path.join(runDir, folder));
    return files
      .filter((file) => extensions.some((ext) => file.toLowerCase().endsWith(ext)))
      .sort()
      .map((file) => `${folder}/${file}`);
  } catch (error) {
    return [];
  }
}

async function readOptionalText(filePath) {
  try {
    return await readFile(filePath, 'utf8');
  } catch (error) {
    return '';
  }
}

async function loadPreferenceContext(gameRoot, config) {
  const feedback = config.feedback || {};
  const preferencesMarkdownPath = path.resolve(gameRoot, feedback.preferencesMarkdown || 'docs/test_preferences.md');
  const feedbackJsonPath = path.resolve(gameRoot, feedback.feedbackJson || 'docs/playtest_feedback.json');
  const preferencesMarkdown = await readOptionalText(preferencesMarkdownPath);
  const feedbackJsonText = await readOptionalText(feedbackJsonPath);
  const context = {
    preferencesMarkdownPath,
    feedbackJsonPath,
    preferencesMarkdown,
    structuredFeedback: null,
    loadErrors: []
  };

  if (feedbackJsonText.trim()) {
    try {
      context.structuredFeedback = JSON.parse(feedbackJsonText);
    } catch (error) {
      context.loadErrors.push(`Unable to parse ${feedbackJsonPath}: ${error.message}`);
    }
  }

  context.hasPreferences = Boolean(preferencesMarkdown.trim() || context.structuredFeedback);
  return context;
}

function assignFindingIds(report) {
  const counters = { D: 0, V: 0, P: 0 };
  for (const issue of report.issues || []) {
    if (issue.id) continue;
    const category = String(issue.category || issue.kind || 'deterministic').toLowerCase();
    const prefix = category === 'visual' ? 'V' : category === 'polish' ? 'P' : 'D';
    counters[prefix] += 1;
    issue.id = `${prefix}-${String(counters[prefix]).padStart(3, '0')}`;
  }

  for (const prompt of report.visualReviewPrompts || []) {
    if (prompt.id) continue;
    counters.V += 1;
    prompt.id = `${'V'}-${String(counters.V).padStart(3, '0')}`;
  }
}

function relative(runDir, filePath) {
  return path.relative(runDir, filePath).split(path.sep).join('/');
}

function resolveVideoMetadata(config, runDir) {
  const outputDir = path.join(runDir, 'videos');
  if (config.recordVideo === false) {
    const skipReason = String(config.videoSkipReason || config.video?.skipReason || '').trim();
    if (!skipReason) {
      throw new Error('Config sets "recordVideo": false but does not provide "videoSkipReason". Video may only be disabled with an explicit reason.');
    }
    return {
      requested: false,
      enabled: false,
      status: 'skipped',
      outputDir,
      files: [],
      skipReason,
      error: null
    };
  }

  return {
    requested: true,
    enabled: true,
    status: 'pending',
    outputDir,
    files: [],
    skipReason: null,
    error: null
  };
}

async function finalizeVideoMetadata(report, runDir) {
  const video = report.video || resolveVideoMetadata({}, runDir);
  video.files = await listArtifactFiles(runDir, 'videos', VIDEO_EXTENSIONS);

  if (!video.enabled) {
    video.status = 'skipped';
    report.video = video;
    return;
  }

  if (video.files.length > 0) {
    video.status = 'recorded';
    report.video = video;
    return;
  }

  video.status = 'missing';
  video.error = video.error || `Video recording was enabled for this Playwright run, but no video files were found in ${relative(runDir, video.outputDir)} after closing the browser context. Use screenshots as fallback evidence and inspect Playwright/browser video support.`;
  report.issues.push({
    category: 'deterministic',
    severity: 'warning',
    checkpoint: 'video',
    title: 'Expected playtest video was not captured',
    detail: video.error
  });
  report.video = video;
}

function finalizeStatus(report, forcedStatus = null) {
  if (forcedStatus) return forcedStatus;
  if ((report.issues || []).some((issue) => issue.severity === 'blocker')) return 'fail';
  if ((report.issues || []).length > 0) return 'pass_with_warnings';
  return 'pass';
}

async function closeContextForVideo(context, report) {
  if (!context) return;
  try {
    await context.close();
  } catch (error) {
    report.video = report.video || {};
    report.video.error = `Unable to close Playwright context while finalizing video: ${error?.message || String(error)}`;
    report.issues.push({
      category: 'deterministic',
      severity: 'warning',
      checkpoint: 'video',
      title: 'Unable to finalize playtest video',
      detail: report.video.error
    });
  }
}

function checkpointDefinition(config, name) {
  return (config.checkpoints || []).find((checkpoint) => checkpoint.name === name) || { name };
}

async function installBridge(page, config) {
  if (await page.evaluate(() => Boolean(window.__AF_TEST__?.getSnapshot))) return;
  if (config.engine?.type === 'phaser') {
    await page.addScriptTag({
      content: phaserRuntimeBridgeSource({
        gameGlobal: config.engine.gameGlobal,
        maxObjects: config.engine.maxObjects,
        forceGenericBridge: config.engine.forceGenericBridge
      })
    });
  }
  await page.waitForFunction(() => Boolean(window.__AF_TEST__?.getSnapshot), null, { timeout: 5000 });
}

async function canvasPoint(page, config, x, y) {
  const rect = await page.locator('canvas').boundingBox();
  if (!rect) throw new Error('Canvas bounding box is unavailable.');
  const width = config.viewport?.width || rect.width;
  const height = config.viewport?.height || rect.height;
  return {
    x: rect.x + x * (rect.width / width),
    y: rect.y + y * (rect.height / height)
  };
}

async function captureCheckpoint(page, runDir, report, config, name, options = {}) {
  const definition = { ...checkpointDefinition(config, name), ...options, name };
  const index = report.timeline.length + 1;
  const snapshot = await page.evaluate((checkpointName) => {
    if (window.__AF_TEST__?.markCheckpoint) return window.__AF_TEST__.markCheckpoint(checkpointName);
    return window.__AF_TEST__.getSnapshot();
  }, name);
  const screenshotPath = path.join(runDir, 'screenshots', `${String(index).padStart(2, '0')}_${name}.png`);
  const snapshotPath = path.join(runDir, 'snapshots', `${String(index).padStart(2, '0')}_${name}.json`);
  await page.screenshot({ path: screenshotPath, fullPage: false });
  await writeJson(snapshotPath, snapshot);

  const issues = [
    ...analyzeGeometry(snapshot, definition, config)
  ];
  report.issues.push(...issues);

  const screenshotRel = relative(runDir, screenshotPath);
  const snapshotRel = relative(runDir, snapshotPath);
  report.visualReviewPrompts.push(createVisualReviewPrompt(definition, screenshotRel, snapshot, config));
  report.timeline.push({
    checkpoint: name,
    description: definition.description || '',
    activeScene: snapshot.activeScene,
    activeScenes: snapshot.activeScenes || [],
    assisted: Boolean(definition.assisted),
    screenshot: screenshotRel,
    snapshot: snapshotRel,
    issueCount: issues.length
  });
}

async function runPolicyStep(page, runDir, report, config, step) {
  switch (step.action) {
    case 'wait':
      await delay(step.ms || 1000);
      break;
    case 'press':
      await page.keyboard.press(step.key);
      break;
    case 'keyDown':
      await page.keyboard.down(step.key);
      break;
    case 'keyUp':
      await page.keyboard.up(step.key);
      break;
    case 'clickCanvas': {
      const point = await canvasPoint(page, config, step.x, step.y);
      await page.mouse.click(point.x, point.y);
      break;
    }
    case 'moveCanvas': {
      const point = await canvasPoint(page, config, step.x, step.y);
      await page.mouse.move(point.x, point.y);
      break;
    }
    case 'evaluate':
      await page.evaluate(step.expression);
      break;
    case 'act':
      await page.evaluate(({ name, payload }) => window.__AF_TEST__?.act?.(name, payload), {
        name: step.name,
        payload: { ...(step.payload || {}), assisted: Boolean(step.assisted) }
      });
      break;
    case 'checkpoint':
      await captureCheckpoint(page, runDir, report, config, step.name, {
        assisted: Boolean(step.assisted),
        description: step.description
      });
      break;
    default:
      throw new Error(`Unknown play policy action: ${step.action}`);
  }
}

function markdownIssues(report) {
  const lines = [`# ${report.gameName} Issues`, ''];
  if (!report.issues.length) {
    lines.push('No deterministic blockers or warnings were found.', '');
  } else {
    for (const issue of report.issues) {
      lines.push(`## ${issue.id || 'D-000'} ${issue.severity}: ${issue.title}`);
      lines.push(`- Checkpoint: ${issue.checkpoint || 'run'}`);
      lines.push(`- Detail: ${issue.detail}`);
      lines.push('');
    }
  }
  lines.push('## Video Evidence');
  const video = report.video || {};
  if (video.files?.length) {
    for (const file of video.files) lines.push(`- Video: ${file}`);
  } else if (video.skipReason) {
    lines.push(`- Video skipped: ${video.skipReason}`);
  } else if (video.error) {
    lines.push(`- Video missing: ${video.error}`);
  } else {
    lines.push('- Video status was not recorded.');
  }
  lines.push('');
  lines.push('## Coverage Notes');
  for (const entry of report.timeline) {
    lines.push(`- ${entry.checkpoint}: ${entry.assisted ? 'assisted' : 'natural'} (${entry.activeScene || 'unknown scene'})`);
  }
  lines.push('');
  return `${lines.join('\n')}\n`;
}

function visualReviewMarkdown(report) {
  const lines = [
    `# ${report.gameName} Visual Review Prompts`,
    '',
    'Use these prompts with a VLM or human visual pass. Add final visual findings back into report.json or issues.md.',
    ''
  ];
  for (const prompt of report.visualReviewPrompts) {
    lines.push(`## ${prompt.id || 'V-000'} ${prompt.checkpoint}`);
    lines.push(`- Screenshot: ${prompt.screenshot}`);
    lines.push(`- Assisted: ${prompt.assisted ? 'yes' : 'no'}`);
    for (const item of prompt.rubric || []) lines.push(`- ${item}`);
    lines.push('');
  }
  return `${lines.join('\n')}\n`;
}

function feedbackPromptMarkdown(report) {
  const preferenceContext = report.preferenceContext || {};
  const lines = [
    `# ${report.gameName} Playtest Feedback Request`,
    '',
    `Report: ${report.runDir}`,
    '',
    'Review the report and respond naturally with the finding IDs you agree or disagree with.',
    '',
    'Speech-friendly examples:',
    '',
    '- "accept D-001"',
    '- "reject V-002 because that crowded look is intentional pressure"',
    '- "downgrade P-001 to polish"',
    '- "remember that dense projectiles are part of the fantasy, only flag them if the player or required UI becomes unreadable"',
    '',
    'User preference can calibrate subjective visual, balance, and polish findings. It should not suppress deterministic blockers such as runtime errors, missing required content, broken controls, clipped required text, or objective playability failures.',
    ''
  ];

  const video = report.video || {};
  lines.push('## Video Evidence');
  if (video.files?.length) {
    for (const file of video.files) lines.push(`- Video: ${file}`);
  } else if (video.skipReason) {
    lines.push(`- Video skipped: ${video.skipReason}`);
  } else if (video.error) {
    lines.push(`- Video missing: ${video.error}`);
  } else {
    lines.push('- Video status was not recorded.');
  }
  lines.push('');

  lines.push('## Existing Preference Context');
  if (preferenceContext.hasPreferences) {
    lines.push(`- Preferences file: ${preferenceContext.preferencesMarkdownPath}`);
    lines.push(`- Structured feedback file: ${preferenceContext.feedbackJsonPath}`);
    if (preferenceContext.preferencesMarkdown?.trim()) {
      lines.push('');
      lines.push('```md');
      lines.push(preferenceContext.preferencesMarkdown.trim());
      lines.push('```');
    }
  } else {
    lines.push('- No repo-local playtest preferences were loaded for this run.');
  }
  lines.push('');

  lines.push('## Deterministic Findings');
  const deterministic = (report.issues || []).filter((issue) => String(issue.id || '').startsWith('D-'));
  if (deterministic.length) {
    for (const issue of deterministic) {
      lines.push(`- ${issue.id}: [${issue.severity}] ${issue.title} (${issue.checkpoint || 'run'})`);
    }
  } else {
    lines.push('- None.');
  }
  lines.push('');

  lines.push('## Visual Review Items');
  if (report.visualReviewPrompts?.length) {
    for (const prompt of report.visualReviewPrompts) {
      lines.push(`- ${prompt.id}: ${prompt.checkpoint} (${prompt.screenshot})`);
    }
  } else {
    lines.push('- None.');
  }
  lines.push('');

  lines.push('## Agent Follow-Up');
  lines.push('After receiving user feedback, update `docs/test_preferences.md` with durable subjective preferences and `docs/playtest_feedback.json` when structured history is useful. Reference this run directory and the finding IDs.');
  lines.push('');

  return `${lines.join('\n')}\n`;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.config) {
    throw new Error('Usage: npm run playtest -- --config configs/<game>.config.json');
  }

  const configPath = path.resolve(args.config);
  const config = JSON.parse(await readFile(configPath, 'utf8'));
  const gameRoot = path.resolve(config.gameRoot || process.cwd());
  const runDir = path.resolve(
    args['run-dir'] || path.join(gameRoot, config.artifactRoot || 'test_result', `${timestamp()}_${config.iterationName || 'automated-playtest'}`)
  );
  const videoMetadata = resolveVideoMetadata(config, runDir);
  await mkdir(path.join(runDir, 'screenshots'), { recursive: true });
  await mkdir(path.join(runDir, 'snapshots'), { recursive: true });
  await mkdir(path.join(runDir, 'videos'), { recursive: true });
  await mkdir(path.join(runDir, 'logs'), { recursive: true });
  const preferenceContext = await loadPreferenceContext(gameRoot, config);

  const report = {
    gameName: config.gameName || 'Browser Game',
    status: 'running',
    startedAt: new Date().toISOString(),
    configPath,
    runDir,
    preferenceContext,
    video: videoMetadata,
    feedbackPrompt: 'playtest-feedback.md',
    timeline: [],
    issues: [],
    visualReviewPrompts: [],
    console: [],
    pageErrors: []
  };

  let server = null;
  let browser = null;
  let context = null;
  try {
    server = await startServer(config, gameRoot, path.join(runDir, 'logs', 'dev-server.log'));
    browser = await chromium.launch({ headless: !args.headed });
    context = await browser.newContext({
      viewport: config.viewport || { width: 1280, height: 720 },
      ...(videoMetadata.enabled ? { recordVideo: { dir: videoMetadata.outputDir } } : {})
    });
    const page = await context.newPage();
    page.on('console', (message) => {
      report.console.push({ type: message.type(), text: message.text(), location: message.location() });
    });
    page.on('pageerror', (error) => {
      report.pageErrors.push({ message: error.message, stack: error.stack });
    });

    await page.goto(config.targetUrl, { waitUntil: 'domcontentloaded' });
    await page.locator('canvas').first().waitFor({ state: 'visible', timeout: config.canvasTimeoutMs || 15000 });
    await installBridge(page, config);

    const canvasSummary = await getCanvasPixelSummary(page);
    report.canvas = canvasSummary;
    report.issues.push(...analyzeCanvas(canvasSummary, config));

    for (const step of config.playPolicy?.steps || []) {
      await runPolicyStep(page, runDir, report, config, step);
    }

    report.issues.push(...analyzeRuntime(report, config));
    await closeContextForVideo(context, report);
    context = null;
    await finalizeVideoMetadata(report, runDir);
    report.status = finalizeStatus(report);
    report.finishedAt = new Date().toISOString();
    assignFindingIds(report);

    await writeJson(path.join(runDir, 'report.json'), report);
    await writeFile(path.join(runDir, 'issues.md'), markdownIssues(report));
    await writeFile(path.join(runDir, 'visual-review.md'), visualReviewMarkdown(report));
    await writeFile(path.join(runDir, 'playtest-feedback.md'), feedbackPromptMarkdown(report));
    await writeHtmlReport(runDir);
  } catch (error) {
    await closeContextForVideo(context, report);
    context = null;
    await finalizeVideoMetadata(report, runDir);
    report.status = 'error';
    report.finishedAt = new Date().toISOString();
    report.issues.push({
      severity: 'blocker',
      checkpoint: 'run',
      title: 'Playtest runner failed',
      detail: error?.stack || error?.message || String(error)
    });
    assignFindingIds(report);
    await writeJson(path.join(runDir, 'report.json'), report);
    await writeFile(path.join(runDir, 'issues.md'), markdownIssues(report));
    await writeFile(path.join(runDir, 'visual-review.md'), visualReviewMarkdown(report));
    await writeFile(path.join(runDir, 'playtest-feedback.md'), feedbackPromptMarkdown(report));
    await writeHtmlReport(runDir);
    throw error;
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (server) await server.stop().catch(() => {});
  }

  console.log(runDir);
  if (report.status === 'fail' || report.status === 'error') process.exitCode = 1;
}

await main();
