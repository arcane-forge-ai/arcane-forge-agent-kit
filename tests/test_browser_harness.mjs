import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { analyzeRuntime } from '../skills/arcane-forge-game-agent/assets/browser-test-harness/src/checks/runtime.mjs';
import { writeHtmlReport } from '../skills/arcane-forge-game-agent/assets/browser-test-harness/src/report-html.mjs';
import { analyzeCanvas } from '../skills/arcane-forge-game-agent/assets/browser-test-harness/src/checks/canvas.mjs';

test('WebGL readback needs screenshot corroboration while a blank 2D canvas blocks', () => {
  const summary = { exists: true, readable: true, uniqueColors: 1 };
  assert.equal(analyzeCanvas(summary)[0].severity, 'blocker');
  assert.equal(analyzeCanvas({ ...summary, source: 'webgl' })[0].severity, 'warning');
  assert.deepEqual(analyzeCanvas({ ...summary, uniqueColors: 12 }), []);
});

test('missing required coverage blocks a successful run', () => {
  const report = { timeline: [{ checkpoint: 'menu' }], console: [], pageErrors: [] };
  const config = { checkpoints: [{ name: 'menu' }, { name: 'completion' }, { name: 'bonus', required: false }] };
  const issues = analyzeRuntime(report, config);
  assert.equal(issues.length, 1);
  assert.equal(issues[0].severity, 'blocker');
  assert.equal(issues[0].checkpoint, 'completion');
  report.timeline.push({ checkpoint: 'completion' });
  assert.deepEqual(analyzeRuntime(report, config), []);
});

test('runtime errors remain blockers despite console exceptions', () => {
  const issues = analyzeRuntime({ pageErrors: [{ message: 'broken control' }],
    console: [{ type: 'error', text: 'expected fixture error' }] },
  { allowedConsolePatterns: ['expected fixture'] });
  assert.equal(issues.length, 1);
  assert.equal(issues[0].severity, 'blocker');
});

test('HTML report retains video skip evidence and pairs every generated document safely', async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'af-report-'));
  await writeFile(path.join(directory, 'report.json'), JSON.stringify({
    gameName: 'Fixture <script>unsafe()</script>', status: 'pass', timeline: [], issues: [],
    video: { enabled: false, status: 'skipped', skipReason: 'Fixture environment has no recorder' }
  }));
  for (const name of ['issues', 'visual-review', 'playtest-feedback']) {
    await writeFile(path.join(directory, `${name}.md`), '# Fixture\n\n<script>unsafe()</script>');
  }
  const result = await writeHtmlReport(directory);
  const report = await readFile(result, 'utf8');
  assert.ok(report.includes('Fixture environment has no recorder'));
  assert.ok(report.includes('href="playtest-feedback.html"'));
  assert.ok(!report.includes('<script>'));
  for (const name of ['issues', 'visual-review', 'playtest-feedback']) {
    const html = await readFile(path.join(directory, `${name}.html`), 'utf8');
    assert.ok(html.includes('color-scheme:dark'));
    assert.ok(html.includes('&lt;script&gt;'));
    assert.ok(!html.includes('<script>'));
  }
});
