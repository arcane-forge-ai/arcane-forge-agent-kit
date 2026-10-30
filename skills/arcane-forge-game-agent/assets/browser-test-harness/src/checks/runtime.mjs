export function analyzeRuntime(report, config = {}) {
  const issues = [];
  const reached = new Set((report.timeline || []).map((entry) => entry.checkpoint));
  for (const checkpoint of config.checkpoints || []) {
    if (checkpoint.required === false || reached.has(checkpoint.name)) continue;
    issues.push({
      severity: 'blocker',
      checkpoint: checkpoint.name,
      title: 'Required checkpoint was not reached',
      detail: `The configured play policy did not capture "${checkpoint.name}". Complete the coverage or explicitly mark the checkpoint optional.`
    });
  }
  for (const error of report.pageErrors || []) {
    issues.push({
      severity: 'blocker',
      checkpoint: 'run',
      title: 'Unhandled page error',
      detail: error.message || String(error),
      evidence: error
    });
  }

  const allowedPatterns = (config.allowedConsolePatterns || []).map((pattern) => new RegExp(pattern));
  for (const entry of report.console || []) {
    if (entry.type !== 'error') continue;
    if (allowedPatterns.some((pattern) => pattern.test(entry.text || ''))) continue;
    issues.push({
      severity: config.consoleErrorSeverity || 'warning',
      checkpoint: 'run',
      title: 'Browser console error',
      detail: entry.text || 'Console error without text.',
      evidence: entry
    });
  }

  return issues;
}
