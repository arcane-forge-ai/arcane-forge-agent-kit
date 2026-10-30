export async function getCanvasPixelSummary(page, selector = 'canvas') {
  return page.evaluate((canvasSelector) => {
    const canvas = document.querySelector(canvasSelector);
    if (!canvas) return { exists: false, readable: false, reason: 'canvas not found' };

    const summary = {
      exists: true,
      readable: false,
      width: canvas.width,
      height: canvas.height,
      uniqueColors: 0,
      sampledPixels: 0,
      reason: ''
    };

    function summarizePixels(data) {
      const colors = new Set();
      for (let index = 0; index < data.length; index += 4) {
        colors.add(data[index] + ',' + data[index + 1] + ',' + data[index + 2] + ',' + data[index + 3]);
      }
      summary.readable = true;
      summary.uniqueColors = colors.size;
      summary.sampledPixels = data.length / 4;
      return summary;
    }

    try {
      const ctx2d = canvas.getContext('2d');
      if (ctx2d) {
        const width = Math.max(1, Math.min(canvas.width, 64));
        const height = Math.max(1, Math.min(canvas.height, 64));
        // Sample the full scene, not just its often-uniform top-left corner.
        const sample = document.createElement('canvas');
        sample.width = width;
        sample.height = height;
        const sampler = sample.getContext('2d');
        sampler.drawImage(canvas, 0, 0, width, height);
        const data = sampler.getImageData(0, 0, width, height).data;
        return summarizePixels(data);
      }
    } catch (error) {
      summary.reason = String(error?.message || error);
    }

    try {
      const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
      if (gl) {
        summary.source = 'webgl';
        // WebGL may clear its drawing buffer between frames. An apparent blank
        // readback needs screenshot corroboration before it can block a build.
        const width = Math.max(1, Math.min(canvas.width, 64));
        const height = Math.max(1, Math.min(canvas.height, 64));
        const data = new Uint8Array(width * height * 4);
        gl.readPixels(Math.max(0, Math.floor((canvas.width - width) / 2)),
                      Math.max(0, Math.floor((canvas.height - height) / 2)),
                      width, height, gl.RGBA, gl.UNSIGNED_BYTE, data);
        return summarizePixels(data);
      }
    } catch (error) {
      summary.reason = String(error?.message || error);
    }

    if (!summary.reason) summary.reason = 'canvas pixels are not readable';
    return summary;
  }, selector);
}

export function analyzeCanvas(summary, config = {}) {
  const issues = [];
  if (!summary.exists) {
    issues.push({
      severity: 'blocker',
      checkpoint: 'run',
      title: 'Canvas is missing',
      detail: 'A browser-playable game must render a canvas or equivalent game surface.',
      evidence: summary
    });
    return issues;
  }

  if (summary.readable && config.canvas?.mustBeNonBlank !== false && summary.uniqueColors <= 1) {
    issues.push({
      severity: summary.source === 'webgl' ? 'warning' : 'blocker',
      checkpoint: 'run',
      title: 'Canvas appears blank',
      detail: summary.source === 'webgl'
        ? 'WebGL readback found one or fewer colors; inspect the screenshot because the drawing buffer may have been cleared.'
        : 'Full-canvas pixel sampling found one or fewer unique colors after loading.',
      evidence: summary
    });
  }

  return issues;
}
