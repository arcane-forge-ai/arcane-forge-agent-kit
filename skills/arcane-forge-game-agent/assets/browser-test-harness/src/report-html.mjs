import { readdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

async function listFiles(runDir, folder, extensions) {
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

function issueCard(issue) {
  const severity = String(issue.severity || 'info').toLowerCase();
  return `<article class="issue ${escapeHtml(severity)}">
    <div class="meta">${escapeHtml(issue.id || 'untracked')} / ${escapeHtml(severity)} / ${escapeHtml(issue.checkpoint || 'run')}</div>
    <h3>${escapeHtml(issue.title)}</h3>
    <p>${escapeHtml(issue.detail)}</p>
  </article>`;
}

function issuesHtml(issues) {
  if (!issues?.length) return '<p class="muted">No findings in this category.</p>';
  return `<div class="issues">${issues.map(issueCard).join('')}</div>`;
}

function videoEvidenceHtml(report, videos) {
  const video = report.video || {};
  if (videos.length) {
    return videos.map((file) => `<video controls src="${escapeHtml(file)}"></video>`).join('');
  }
  if (video.skipReason) {
    return `<p class="muted">Video recording skipped: ${escapeHtml(video.skipReason)}</p>`;
  }
  if (video.error) {
    return `<p class="muted">Video missing: ${escapeHtml(video.error)}</p>`;
  }
  if (video.enabled) {
    return `<p class="muted">Video recording was expected, but no video files were found in ${escapeHtml(video.outputDir || 'videos')}.</p>`;
  }
  return '<p class="muted">No video metadata was recorded for this run.</p>';
}

export async function writeHtmlReport(runDir) {
  // Every generated Markdown artifact also has a standalone browser view.
  for (const name of ['issues', 'visual-review', 'playtest-feedback']) {
    let text;
    try {
      text = await readFile(path.join(runDir, `${name}.md`), 'utf8');
    } catch (error) {
      if (error.code === 'ENOENT') continue;
      throw error;
    }
    await writeFile(path.join(runDir, `${name}.html`), `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escapeHtml(name)}</title><style>:root{color-scheme:dark;font-family:system-ui;background:#0b1020;color:#e8edff}main{max-width:960px;margin:32px auto;padding:24px}a{color:#94c7ff}pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6}</style></head>
<body><main><a href="report.html">Playtest report</a><pre>${escapeHtml(text)}</pre></main></body></html>\n`);
  }
  const report = JSON.parse(await readFile(path.join(runDir, 'report.json'), 'utf8'));
  const screenshots = await listFiles(runDir, 'screenshots', ['.png', '.jpg', '.jpeg', '.webp']);
  const videos = report.video?.files?.length
    ? report.video.files
    : await listFiles(runDir, 'videos', ['.webm', '.mp4', '.mov']);
  const timelineByScreenshot = new Map((report.timeline || []).map((entry) => [entry.screenshot, entry]));
  const blockers = (report.issues || []).filter((issue) => issue.severity === 'blocker');
  const warnings = (report.issues || []).filter((issue) => issue.severity !== 'blocker');
  const preferenceContext = report.preferenceContext || {};
  const videoStatus = report.video?.status || (videos.length ? 'recorded' : 'unknown');

  const timelineRows = (report.timeline || []).map((entry, index) => `<tr>
    <td>${index + 1}</td>
    <td>${escapeHtml(entry.checkpoint)}</td>
    <td>${escapeHtml(entry.activeScene || '')}</td>
    <td>${entry.assisted ? 'assisted' : 'natural'}</td>
    <td>${escapeHtml(entry.issueCount)}</td>
    <td><a href="${escapeHtml(entry.screenshot)}">${escapeHtml(entry.screenshot)}</a></td>
  </tr>`).join('');

  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(report.gameName)} Playtest Report</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b0f12;
      --panel: #151b20;
      --panel-2: #1d252b;
      --text: #f5f7f8;
      --muted: #9ca9b1;
      --line: #32404a;
      --accent: #70d6ff;
      --good: #7ee787;
      --warn: #f2cc60;
      --bad: #ff7b72;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--bg); color: var(--text); }
    header, main { padding: 28px clamp(18px, 4vw, 56px); }
    header { border-bottom: 1px solid var(--line); background: #10161a; }
    h1, h2, h3 { margin: 0; letter-spacing: 0; }
    h1 { font-size: clamp(28px, 4vw, 44px); }
    h2 { margin-bottom: 14px; font-size: 22px; }
    h3 { font-size: 17px; }
    section { margin-bottom: 24px; padding: 18px; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; }
    .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-top: 18px; }
    .metric { padding: 14px; background: var(--panel-2); border: 1px solid var(--line); border-radius: 6px; }
    .metric span { display: block; color: var(--muted); font-size: 12px; text-transform: uppercase; }
    .metric strong { display: block; margin-top: 6px; font-size: 20px; overflow-wrap: anywhere; }
    .muted { color: var(--muted); }
    .gallery { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
    figure { margin: 0; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; background: #050708; }
    img, video { display: block; width: 100%; background: #000; }
    figcaption { padding: 10px 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 13px; }
    table { width: 100%; border-collapse: collapse; }
    th, td { padding: 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
    th { color: var(--accent); font-size: 12px; text-transform: uppercase; }
    a { color: var(--accent); }
    .issues { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
    .issue { padding: 14px; background: var(--panel-2); border: 1px solid var(--line); border-left: 4px solid var(--warn); border-radius: 6px; }
    .issue.blocker { border-left-color: var(--bad); }
    .issue .meta { color: var(--muted); font-size: 12px; text-transform: uppercase; margin-bottom: 8px; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #080b0d; border: 1px solid var(--line); border-radius: 6px; padding: 12px; color: var(--muted); }
  </style>
</head>
<body>
  <header>
    <h1>${escapeHtml(report.gameName)} Playtest Report</h1>
    <p class="muted">${escapeHtml(report.startedAt)} - ${escapeHtml(report.status)}</p>
    <div class="summary">
      <div class="metric"><span>Status</span><strong>${escapeHtml(report.status)}</strong></div>
      <div class="metric"><span>Checkpoints</span><strong>${(report.timeline || []).length}</strong></div>
      <div class="metric"><span>Blockers</span><strong>${blockers.length}</strong></div>
      <div class="metric"><span>Warnings</span><strong>${warnings.length}</strong></div>
      <div class="metric"><span>Video</span><strong>${escapeHtml(videoStatus)}</strong></div>
    </div>
  </header>
  <main>
    <section>
      <h2>Timeline</h2>
      <table>
        <thead><tr><th>#</th><th>Checkpoint</th><th>Scene</th><th>Coverage</th><th>Issues</th><th>Screenshot</th></tr></thead>
        <tbody>${timelineRows}</tbody>
      </table>
    </section>
    <section>
      <h2>Screenshots</h2>
      <div class="gallery">${screenshots.map((file) => {
        const entry = timelineByScreenshot.get(file);
        return `<figure><img src="${escapeHtml(file)}" alt="${escapeHtml(entry?.checkpoint || file)}"><figcaption>${escapeHtml(entry?.checkpoint || file)} - ${escapeHtml(entry?.activeScene || '')}</figcaption></figure>`;
      }).join('')}</div>
    </section>
    <section>
      <h2>Videos</h2>
      ${videoEvidenceHtml(report, videos)}
    </section>
    <section>
      <h2>Blockers</h2>
      ${issuesHtml(blockers)}
    </section>
    <section>
      <h2>Warnings And Polish</h2>
      ${issuesHtml(warnings)}
    </section>
    <section>
      <h2>User Feedback</h2>
      <p class="muted">Use stable finding IDs when giving feedback. Open the <a href="playtest-feedback.html">feedback prompt</a> or its <a href="${escapeHtml(report.feedbackPrompt || 'playtest-feedback.md')}">Markdown source</a>.</p>
      <pre>Examples:
accept D-001
reject V-002 because that crowded look is intentional pressure
downgrade P-001 to polish
remember that dense projectiles are part of the fantasy, only flag them if required UI becomes unreadable</pre>
    </section>
    <section>
      <h2>Applied Preferences</h2>
      ${preferenceContext.hasPreferences ? `<pre>${escapeHtml(preferenceContext.preferencesMarkdown || JSON.stringify(preferenceContext.structuredFeedback || {}, null, 2))}</pre>` : '<p class="muted">No repo-local playtest preferences were loaded for this run.</p>'}
    </section>
    <section>
      <h2>Visual Review Prompts</h2>
      <pre>${escapeHtml(JSON.stringify(report.visualReviewPrompts || [], null, 2))}</pre>
    </section>
  </main>
</body>
</html>`;

  const output = path.join(runDir, 'report.html');
  await writeFile(output, html);
  return output;
}
