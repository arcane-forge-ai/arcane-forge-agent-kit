const defaultRubric = [
  'Is the objective understandable from the screenshot without reading runtime state?',
  'Are required UI labels readable, inside bounds, and not overlapping controls or gameplay?',
  'Are player, hazards, interactables, rewards, and progression signals visually distinguishable?',
  'Do sprite scale and information density match the intended gameplay context?',
  'Are there missing, placeholder, low-effort, inconsistent, or off-theme assets?',
  'Are subjective art or polish issues worth reporting even if non-blocking?'
];

export function createVisualReviewPrompt(checkpoint, screenshot, snapshot, config = {}) {
  return {
    checkpoint: checkpoint.name,
    description: checkpoint.description || '',
    screenshot,
    expectedScene: checkpoint.expectedScene || null,
    assisted: Boolean(checkpoint.assisted),
    context: {
      activeScene: snapshot.activeScene,
      activeScenes: snapshot.activeScenes || [],
      canvas: snapshot.canvas,
      visibleAssetKeys: snapshot.visibleAssetKeys || [],
      textCount: (snapshot.text || []).length
    },
    rubric: config.visualReview?.rubric || defaultRubric
  };
}
