# Arcane Forge Workflows

## Design Mode

Use when starting a new game or filling missing design docs.

1. Inspect any existing `docs/` files and source code.
2. Interview the user for game loop, controls, art direction, audio direction, platform, and success criteria.
3. Save decisions under `docs/` using the docs contract.
4. Add planned image, SFX, and music needs to `docs/asset_manifest.json`.
5. Do not call the Arcane Forge game-design assistant.

## Build Mode

Use when turning docs into a playable game or finishing an existing game.

1. Inspect docs and implementation state.
2. Write `docs/build_plan/<plan_title>.md` before code or asset generation.
3. Ensure an Arcane Forge project exists or load `ARCANE_FORGE_PROJECT_ID`.
4. Generate missing assets with backend APIs.
5. Poll generations, download completed files, and record local paths in the manifest.
6. Integrate assets and code directly in the game repo.
7. Run the repo's build/check command.
8. Verify the result is playable and complete against `docs/gdd.md` or the currently approved plan.
9. For web builds, run a Playwright browser playtest, capture screenshots for each reachable scene, and record the session when the available tooling supports it.
10. Put all test artifacts from each run under `test_result/<timestamp>_<iteration-name>/`, including screenshots, reports, traces, logs, and videos.
11. Update `docs/feature_status.md` and `docs/asset_manifest.json` with verification results and artifact paths when available.

Each `docs/build_plan/<plan_title>.md` file must include:

- Goal and acceptance criteria.
- Code tasks.
- Asset tasks with prompt/source docs.
- Integration order.
- Risks and fallback choices.
- Verification commands, manual checks, expected Playwright coverage for web builds, and the playable-complete criteria from the GDD or current plan.
- The planned test artifact directory name under `test_result/<timestamp>_<iteration-name>/`.

## Iterate Or Add Mechanism

1. Read docs and code around the target mechanic.
2. Update the relevant design doc.
3. Write a new `docs/build_plan/<plan_title>.md` entry for the iteration.
4. Implement the code directly.
5. Generate only assets needed by the change.
6. Update feature status and manifest.

## Game Mutation

A game mutation is a variation of an existing game. It must share at least one meaningful concept with the source game, such as core game loop, theme, mechanisms, progression, controls, or visual language, while giving players a new experience. A mutation may be a reskin, retheme, new mechanism set, new visual treatment, altered progression, or a changed game loop.

Use this workflow before any mutation build:

1. Inspect the source game's docs, code, and current playable state.
2. Draft `docs/delta_pitch.md` describing what stays recognizable, what changes, the intended new player experience, target scope, and acceptance criteria.
3. Discuss the delta pitch with the user and revise it until the user explicitly approves it.
4. Draft `docs/delta_gdd.md` from the approved pitch, including changed systems, unchanged inherited systems, controls, content, art/audio deltas, progression, and acceptance criteria.
5. Discuss the delta GDD with the user and revise it until the user explicitly approves it.
6. After approval, proceed through the normal build workflow with a new `docs/build_plan/<plan_title>.md`.

Do not begin mutation asset generation or code changes before both `docs/delta_pitch.md` and `docs/delta_gdd.md` are approved by the user.

## Reskin Or Retheme

1. Create a new target directory from the source game.
2. Exclude generated or dependency directories such as `.git`, `node_modules`, `build`, `dist`, `.dart_tool`, `.cache`, and platform build outputs.
3. Write theme docs under `docs/`.
4. Write `docs/build_plan/<plan_title>.md`.
5. Regenerate only theme-dependent assets unless mechanics change.
6. Integrate replacement assets and update the manifest.

If the reskin or retheme is intended as a game mutation, follow the Game Mutation approval workflow before this checklist.

## Web Build Playtest

For Phaser, Flutter web, Vite, or any other browser-playable build:

1. Start the local web build or dev server.
2. Create `test_result/<timestamp>_<iteration-name>/` before the run. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name.
3. Use Playwright to load the game in a real browser, configuring screenshots, reports, traces, and videos to write into that directory whenever the tooling supports it.
4. Exercise the core loop, controls, required UI, and win/loss or completion flow.
5. Capture screenshots for each reachable scene, such as loading, menu, gameplay, pause/settings, win, loss, credits, or level-select scenes.
6. Record video when Playwright or the local browser tooling supports it without destabilizing the run.
7. Move any artifacts created elsewhere into the same run directory immediately after the test.
8. Save or reference the run directory in the build plan or `docs/feature_status.md`.
9. Treat blank canvas, missing assets, broken controls, unreachable scenes, or missing completion states as build blockers unless the approved plan explicitly defers them.

## Asset Generation Order

Prefer this order for readability and faster integration:

1. Core player/enemy/world images.
2. UI and secondary images.
3. SFX tied to moment-to-moment interactions, generated through Arcane Forge backend APIs.
4. Music loops and longer ambience, generated through Arcane Forge backend APIs.

Use existing local assets when they already match the docs.

## Audio Generation

Use Arcane Forge SFX and music generation as the default path for planned audio. Code-generated Web Audio tones, synth loops, or other local placeholder audio are allowed only when the backend is unavailable or the user explicitly asks for a temporary fallback. When a fallback is used, record the reason, replacement plan, and affected manifest entries in the current build plan.

## Image Generation Latency And Candidates

Image generation can take several minutes, especially when the upstream provider is slow. Agents should poll patiently and rely on backend terminal states instead of guessing from elapsed time.

For each image asset, generate three candidates by default. Review the candidates against the art doc and asset requirements, mark the selected candidate as favorite when useful, download it, and integrate that selected file. Keep non-selected candidates in backend history unless the user asks for cleanup.
