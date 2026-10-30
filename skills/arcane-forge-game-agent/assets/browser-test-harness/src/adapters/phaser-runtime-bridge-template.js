export function phaserRuntimeBridgeSource(options = {}) {
  const bridgeOptions = JSON.stringify({
    gameGlobal: options.gameGlobal || '__AF_PHASER_GAME__',
    maxObjects: options.maxObjects || 300,
    forceGenericBridge: Boolean(options.forceGenericBridge)
  });

  return String.raw`
(() => {
  const options = ${bridgeOptions};
  if (window.__AF_TEST__?.getSnapshot && !options.forceGenericBridge) return;

  const coverage = {
    scenesVisited: [],
    checkpoints: [],
    actions: [],
    assistedEvents: []
  };

  function uniqPush(list, value) {
    if (value && !list.includes(value)) list.push(value);
  }

  function findGame() {
    const direct = window[options.gameGlobal];
    if (direct?.scene && direct?.textures) return direct;
    const keys = Object.keys(window).slice(0, 500);
    for (const key of keys) {
      try {
        const value = window[key];
        if (value?.scene && value?.textures && value?.canvas) return value;
      } catch (error) {
        // Ignore inaccessible globals.
      }
    }
    return null;
  }

  function canvasInfo() {
    const canvas = document.querySelector('canvas');
    if (!canvas) return { exists: false, width: 0, height: 0, rect: null };
    const rect = canvas.getBoundingClientRect();
    return {
      exists: true,
      width: canvas.width,
      height: canvas.height,
      rect: {
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        width: Math.round(rect.width),
        height: Math.round(rect.height)
      }
    };
  }

  function activeScenes(game) {
    if (!game?.scene?.getScenes) return [];
    try {
      return game.scene.getScenes(true).map((scene) => scene.scene?.key).filter(Boolean);
    } catch (error) {
      return [];
    }
  }

  function allScenes(game) {
    if (!game?.scene?.scenes) return [];
    try {
      return game.scene.scenes.map((scene) => scene.scene?.key).filter(Boolean);
    } catch (error) {
      return [];
    }
  }

  function textureKeys(game) {
    if (!game?.textures?.list) return [];
    return Object.keys(game.textures.list).sort();
  }

  function objectBounds(object) {
    if (!object || object.visible === false) return null;
    let bounds = null;
    try {
      if (typeof object.getBounds === 'function') bounds = object.getBounds();
    } catch (error) {
      bounds = null;
    }
    if (!bounds) {
      const width = object.displayWidth || object.width || 0;
      const height = object.displayHeight || object.height || 0;
      const originX = object.originX ?? 0.5;
      const originY = object.originY ?? 0.5;
      bounds = {
        x: (object.x || 0) - width * originX,
        y: (object.y || 0) - height * originY,
        width,
        height
      };
    }
    return {
      x: Math.round(bounds.x),
      y: Math.round(bounds.y),
      width: Math.round(bounds.width),
      height: Math.round(bounds.height)
    };
  }

  function objectType(object) {
    return object?.type || object?.constructor?.name || 'Unknown';
  }

  function objectSummary(object, index) {
    const bounds = objectBounds(object);
    if (!bounds) return null;
    const textureKey = object?.texture?.key || null;
    const text = typeof object?.text === 'string' ? object.text : null;
    return {
      id: object?.name || object?.id || 'object_' + index,
      type: objectType(object),
      textureKey,
      text,
      visible: object.visible !== false,
      alpha: typeof object.alpha === 'number' ? object.alpha : null,
      depth: typeof object.depth === 'number' ? object.depth : null,
      bounds
    };
  }

  function collectObjects(scene) {
    const children = scene?.children?.list;
    if (!Array.isArray(children)) return [];
    return children.slice(0, options.maxObjects).map(objectSummary).filter(Boolean);
  }

  function collectSceneSummaries(game) {
    const active = activeScenes(game);
    const scenes = [];
    for (const key of active) {
      let scene = null;
      try {
        scene = game.scene.getScene(key);
      } catch (error) {
        scene = null;
      }
      const objects = collectObjects(scene);
      scenes.push({
        key,
        objectCount: objects.length,
        text: objects.filter((object) => typeof object.text === 'string'),
        objects
      });
    }
    return scenes;
  }

  function visibleAssetKeys(sceneSummaries) {
    const keys = new Set();
    for (const scene of sceneSummaries) {
      for (const object of scene.objects || []) {
        if (object.textureKey) keys.add(object.textureKey);
      }
    }
    return Array.from(keys).sort();
  }

  function getSnapshot() {
    const game = findGame();
    const active = activeScenes(game);
    active.forEach((key) => uniqPush(coverage.scenesVisited, key));
    const scenes = collectSceneSummaries(game);
    const text = scenes.flatMap((scene) => scene.text.map((entry) => ({ ...entry, scene: scene.key })));
    return {
      timestamp: new Date().toISOString(),
      hasGame: Boolean(game),
      engine: 'phaser',
      canvas: canvasInfo(),
      activeScenes: active,
      activeScene: active[active.length - 1] || null,
      allScenes: allScenes(game),
      textureKeys: textureKeys(game),
      visibleAssetKeys: visibleAssetKeys(scenes),
      scenes,
      text,
      coverage: { ...coverage }
    };
  }

  function markCheckpoint(name) {
    uniqPush(coverage.checkpoints, name);
    return getSnapshot();
  }

  function act(name, payload = {}) {
    coverage.actions.push({ name, payload, at: Date.now() });
    if (payload.assisted) {
      coverage.assistedEvents.push({ name, payload, at: Date.now() });
    }
    return { ok: false, reason: 'Generic Phaser bridge has no game-specific assisted actions.' };
  }

  window.__AF_TEST__ = {
    getSnapshot,
    markCheckpoint,
    getCoverage: () => ({ ...coverage }),
    act
  };
})();
`;
}
