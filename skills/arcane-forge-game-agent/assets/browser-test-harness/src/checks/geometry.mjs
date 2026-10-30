function intersects(a, b) {
  return a.x < b.x + b.width &&
    a.x + a.width > b.x &&
    a.y < b.y + b.height &&
    a.y + a.height > b.y;
}

function isOutside(bounds, width, height, tolerance = 2) {
  return bounds.x + bounds.width < -tolerance ||
    bounds.y + bounds.height < -tolerance ||
    bounds.x > width + tolerance ||
    bounds.y > height + tolerance;
}

export function analyzeGeometry(snapshot, checkpoint = {}, config = {}) {
  const issues = [];
  const canvas = snapshot.canvas || {};
  const viewportWidth = canvas.width || config.viewport?.width || 0;
  const viewportHeight = canvas.height || config.viewport?.height || 0;

  if (!snapshot.hasGame && config.engine?.type === 'phaser') {
    issues.push({
      severity: 'warning',
      checkpoint: checkpoint.name,
      title: 'Generic Phaser bridge cannot access game instance',
      detail: 'Expose the Phaser game as window.__AF_PHASER_GAME__ or provide a custom window.__AF_TEST__ bridge for stronger state checks.',
      evidence: { activeScene: snapshot.activeScene }
    });
  }

  if (checkpoint.expectedScene) {
    const activeScenes = snapshot.activeScenes || [];
    if (!activeScenes.includes(checkpoint.expectedScene)) {
      issues.push({
        severity: 'blocker',
        checkpoint: checkpoint.name,
        title: 'Expected scene is not active',
        detail: `Expected scene "${checkpoint.expectedScene}" to be active. Active scenes: ${activeScenes.join(', ') || 'none'}.`,
        evidence: { expectedScene: checkpoint.expectedScene, activeScenes }
      });
    }
  }

  const missingTextures = (config.requiredTextureKeys || []).filter((key) => !(snapshot.textureKeys || []).includes(key));
  if (missingTextures.length > 0) {
    issues.push({
      severity: 'blocker',
      checkpoint: checkpoint.name,
      title: 'Required texture keys are missing',
      detail: `Missing texture keys: ${missingTextures.join(', ')}.`,
      evidence: { missingTextures }
    });
  }

  for (const entry of snapshot.text || []) {
    const bounds = entry.bounds || entry;
    if (!bounds || entry.visible === false) continue;
    if (bounds.width <= 0 || bounds.height <= 0) {
      issues.push({
        severity: 'warning',
        checkpoint: checkpoint.name,
        title: 'Visible text has empty bounds',
        detail: `Text "${entry.text || entry.id || 'unknown'}" has non-positive bounds.`,
        evidence: entry
      });
    } else if (viewportWidth && viewportHeight && isOutside(bounds, viewportWidth, viewportHeight)) {
      issues.push({
        severity: 'warning',
        checkpoint: checkpoint.name,
        title: 'Visible text is outside the canvas',
        detail: `Text "${entry.text || entry.id || 'unknown'}" appears outside the visible game surface.`,
        evidence: entry
      });
    }
  }

  const allObjects = (snapshot.scenes || []).flatMap((scene) =>
    (scene.objects || []).map((object) => ({ ...object, scene: scene.key }))
  );
  const byId = new Map(allObjects.map((object) => [object.id, object]));
  for (const pair of config.forbiddenOverlaps || []) {
    const first = byId.get(pair[0]);
    const second = byId.get(pair[1]);
    if (first?.bounds && second?.bounds && intersects(first.bounds, second.bounds)) {
      issues.push({
        severity: 'blocker',
        checkpoint: checkpoint.name,
        title: 'Forbidden UI overlap',
        detail: `${pair[0]} overlaps ${pair[1]}.`,
        evidence: { first, second }
      });
    }
  }

  return issues;
}
