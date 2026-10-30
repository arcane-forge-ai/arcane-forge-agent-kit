# Automated Game Testing

Use this reference for browser-playable Arcane Forge games after a build or iteration. The goal is a hybrid test: deterministic checks for facts the browser can prove, plus screenshot/VLM review for human-like visual judgment.

## Core Principle

Read the game before testing it. Inspect `docs/gdd.md`, current build plans, `docs/feature_status.md`, `docs/art_design.md`, `docs/asset_manifest.json`, and the source entry points enough to understand controls, objective, core loop, progression, upgrades/rewards, win/loss or completion states, UI surfaces, and intended art scale. Ask the user or developer only when those facts are not discoverable.

Random input is only a fallback. A useful game test should derive a lightweight play policy from the docs and runtime state so it can reach representative deeper gameplay.

Before judging subjective visual or feel issues, also read repo-local test calibration files when present:

- `docs/test_preferences.md`: human-readable owner preferences and accepted design intent.
- `docs/playtest_feedback.json`: structured feedback history keyed by finding IDs or preference areas.

## Test Plan Shape

Record the plan in the build plan, test script, or report metadata:

- Artifact directory: `test_result/<timestamp>_<iteration-name>/`.
- Target URL, viewport sizes, engine/build mode, and any query flags.
- Controls and simple play policy.
- Required checkpoints, screenshots, and video expectations.
- Deterministic assertions.
- Visual/VLM review prompts.
- Coverage goals, including deeper progression states.
- Natural versus assisted events allowed for the run.
- Video capture method, artifact path, and explicit skip criteria.
- Time budget and stop conditions.

## Harness Template

When the game repo does not already have a suitable harness, resolve `assets/browser-test-harness/` from the installed skill and copy it into the selected workspace's `test_result/<timestamp>_<iteration>/harness/`, or a repo-local tools directory explicitly intended for reusable tests. Do not assume a personal temporary-directory layout. Then:

1. Run `npm install` in the copied harness.
2. Create a target-game config from `configs/example-game.config.json`.
3. Add a dev-only game bridge if the game does not already expose `window.__AF_TEST__`.
4. Write a lightweight play policy from the game docs and source.
5. Run `npm run playtest -- --config configs/<game>.config.json`.

The template is intentionally generic. It provides Playwright orchestration, artifact directories, screenshots, video, runtime logging, deterministic checks, visual review prompts, and an HTML report. It does not include game-specific strategy such as lanes, squads, waves, shops, bosses, puzzle rules, or scoring systems. Those belong in the generated per-game config and optional bridge extension.

Every configured checkpoint is required by default: a run fails when the play policy does not capture it. Set `required: false` only for an explicitly optional checkpoint. Customize the example policy before use; its menu/start steps alone do not cover the declared deeper-progression and completion checkpoints. Visual review prompts still need an agent or human to inspect the screenshots; deterministic success does not complete that review.

When `server.enabled` is true, the runner starts and owns the configured dev server, rejecting a URL that already responds. Choose a free port. Set `server.enabled` to false only when intentionally testing an existing server. Startup failures stop the run instead of silently attaching to another local app.

The template enables Playwright video recording by default. Leave `recordVideo` omitted or set it to `true` for normal playtests. Set `recordVideo` to `false` only when recording is genuinely unavailable or destabilizes the run, and include `videoSkipReason` so the report can explain the missing video.

## Runtime Bridge

When source edits are reasonable, add a dev-only bridge behind a test/debug flag such as `?qa=1`:

```js
window.__AF_TEST__ = {
  getSnapshot() {
    return {
      scene: "GameScene",
      phase: "combat",
      timeMs: 12345,
      player: {},
      entities: [],
      ui: [],
      dialogs: [],
      text: [],
      assets: [],
      coverage: {}
    };
  },
  act(name, payload) {},
  getCoverage() {
    return {};
  }
};
```

Expose enough state to make testing honest: scene, phase, player position/health/resources, entities relevant to the game, interactive objects, progression state, visible UI/text bounds, loaded assets, and coverage flags. Keep bridge-only actions dev-only and label them as assisted in reports.

## Deterministic Checks

Use Playwright, DOM APIs, engine state, bridge snapshots, and canvas probes for hard facts:

- Boot: page loads, canvas is nonblank, no fatal console/page errors, expected scene appears.
- Controls: documented keyboard/mouse/touch inputs move or act as expected.
- Scene flow: loading, menu, gameplay, pause/settings, level/select screens, win/loss or completion states are reachable when required.
- Game state: health, score/resources, enemy/projectile/collectible counts, objectives, upgrades, rewards, boss/special encounters, and progression milestones change consistently.
- UI geometry: required DOM/HUD elements are visible, inside viewport/safe areas, not overlapping required controls or dialogs, and not clipped.
- Text: required labels fit their containers and remain legible at target viewports. Use OCR or geometry signals when available, but always keep screenshots as evidence.
- Assets: planned assets from `docs/asset_manifest.json` are loaded/integrated, visible at the intended scale, and not obvious placeholders unless explicitly accepted.
- Coverage: every required checkpoint is marked reached naturally or assisted.

Treat objective facts as blockers when they break required gameplay or UI. Examples: blank canvas, fatal runtime error, broken controls, unreachable required state, missing required asset, missing loss/win/completion flow, clipped required text, or corroborated UI overlap that blocks play/readability.

## Visual And VLM Review

Capture screenshots at every critical event and ask a VLM or human-style visual pass to review them when available. Review for:

- UI overlaps, unsafe margins, occlusion of playfield or controls, and modal/dialog layering.
- Text readability, contrast, truncation, tiny labels, and labels escaping their bounds.
- Whether visual hierarchy makes the objective, player, enemies, projectiles, rewards, and danger readable.
- Whether sprite size matches the intended design context, especially after the run reaches the planned multi-entity, crowd, or small-sprite state.
- Placeholder, missing, low-effort, inconsistent, or off-theme image assets.
- Art polish concerns such as awkward crops, muddy silhouettes, unreadable generated images, or unattractive results.

VLM judgment is not "only advisory": visual findings must be included in the report. Use deterministic evidence to gate objective failures, and use VLM/human-like review to create warnings or blockers. If the VLM flags an objective issue such as overlap or unreadable required text, corroborate with screenshot evidence, DOM/geometry/OCR/state when possible, and make it blocking when it affects required play or comprehension. Subjective polish issues should remain warnings unless the approved plan makes that quality bar required.

## Long-Enough Play

The test must cover the game the docs describe, not just startup. For each game, define deeper-state targets such as:

- First successful core-loop action.
- First failure/damage/miss case.
- First upgrade, reward, shop, growth, or progression choice.
- A denser combat or puzzle state than the opening seconds.
- Boss, elite, wave change, level transition, or special encounter when applicable.
- Win/loss/completion flow.

Use a simple policy: read snapshot state, choose an intended target, route, timing, or objective, move or act for short windows, re-evaluate, and prefer reaching planned checkpoints. Random movement is acceptable only for low-risk exploration or when no better control contract exists.

If natural play cannot reach a required checkpoint within the budget, use an assisted action or state change only to expose that UI/state for verification. Mark it as assisted in the timeline and coverage table. A passing assisted screenshot proves the UI/state can render; it does not prove natural balance or progression.

## Reports

Each run directory should include as many of these as the tooling can produce:

- `report.json` with config, environment, coverage, events, issues, video metadata, and artifact paths.
- `issues.md` with blocker/warning/polish findings and reproduction notes.
- `visual-review.md` with screenshot-by-screenshot visual/VLM observations.
- `report.html` showing timeline, screenshots, video links or skip/failure reason, coverage, and findings.
- Screenshots for every checkpoint and bug candidate.
- Video artifact paths, or an explicit video skip/failure reason when video cannot be captured with existing tooling.
- Playwright trace, browser console logs, and dev-server logs when available.

Reports should clearly separate:

- Natural coverage: reached through normal play policy.
- Assisted coverage: reached by bridge/dev-only help.
- Deterministic findings: measured from browser, DOM, engine, bridge, or pixels.
- Visual findings: from screenshot/VLM/human-style review.

Every final user-facing playtest summary must mention the video artifact path or the explicit reason video was skipped or missing. Screenshots are still required at critical events, but they should be presented as checkpoint evidence rather than a silent replacement for an available video recording path.

## Post-Report Calibration Loop

Every report should give findings stable IDs so the user can respond naturally:

- `D-001`, `D-002`: deterministic findings from runtime, state, DOM, geometry, OCR, pixels, or assets.
- `V-001`, `V-002`: visual/VLM findings or visual review prompts.
- `P-001`, `P-002`: subjective polish, art taste, or game-feel findings.

In interactive work or at the final delegated handoff, ask for speech-friendly feedback. During explicitly delegated execution, keep intermediate reports and continue fixing/retesting; do not pause after each failed report. Stop only at human-playtest readiness or a genuine blocker. Use the documented delegated design as the test contract without calling it human-approved. No automatic test establishes that the game is fun. Example handoff:

```text
Review the findings when you can. You can say things like:
"accept D-001", "reject V-002 because enemy crowding is intentional pressure",
"downgrade P-001 to polish", or "remember that high projectile density is part of this game's fantasy".
```

When the user responds, update the game repo:

- Save durable preference summaries in `docs/test_preferences.md`.
- Save structured feedback in `docs/playtest_feedback.json` when practical.
- Reference the source report directory and finding IDs.
- Record whether each subjective finding was accepted, rejected, downgraded, or converted into a design preference.

Future test runs must load these files before visual review and report which preferences were applied. User preference can override or suppress subjective warnings, but it cannot suppress deterministic blockers. If a preferred style creates objective unreadability, control failure, severe overlap, missing content, or performance problems, report the objective evidence and explain that the issue is blocking despite the preference.

Use the user's language when saving preferences. For example, if the owner says dense enemy crowds are intentional because they create pressure and make clearing enemies satisfying, future reports should not flag crowding by itself. They should only flag objective readability or playability failure in that dense state.

## General Lessons From V0 Playtests

- A shallow menu-to-first-failure run can miss the real game. Read the docs to identify the progression states that must be covered.
- Do not judge sprite scale, crowding, or information density before reaching the intended gameplay context.
- Debug overlays can pollute player-facing visual review. Use dev/test state bridges, but keep critical screenshots representative of the actual player view.
- Assisted checkpoints are useful for exposing hard-to-reach UI states after natural play has covered the surrounding loop, but they must be labeled.
- Visual warnings still matter when the run passes. Report dense-state readability, UI competing with gameplay, modal layering, placeholder assets, and subjective polish issues.
