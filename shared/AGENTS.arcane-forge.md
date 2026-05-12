# Arcane Forge Agent Instructions

These instructions are portable across Codex, OpenClaw, Hermes, or any coding agent working in an Arcane Forge game workspace.

## Purpose

Replace the Arcane Forge GUI flow with an agent workflow:

1. Design directly with the user and save docs locally.
2. Save a build plan before code or asset work.
3. Edit the game repo directly.
4. Use Arcane Forge backend APIs for project records, image assets, SFX, and music.

## Workspace Rules

- Put all design docs under `./docs`.
- Maintain `docs/asset_manifest.json`.
- In build or iteration work, create a new plan under `docs/build_plan/<plan_title>.md` before generating assets or changing code. Use concise kebab-case titles so plans remain easy to scan over time.
- After each build, verify that the game is playable and complete against `docs/gdd.md` or the currently approved plan. Core gameplay, controls, required content, and win/loss or completion flow must work unless explicitly deferred in the approved plan.
- For web builds such as Phaser, Flutter web, or Vite projects, run a Playwright browser playtest after each build. Capture screenshots for each reachable scene and record the session when the available tooling supports it.
- Every time you run tests or playtests, put all generated test artifacts under `test_result/<timestamp>_<iteration-name>/`, including screenshots, HTML/JUnit reports, traces, logs, and videos. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name. Create the directory before the test run and configure the test tool to write there whenever possible; otherwise move artifacts there immediately after the run.
- Do not call the game-design assistant for v1.
- Do not use embedded opencode as the codegen path unless a future task explicitly changes that rule.
- Image generation can be slow. Poll patiently and do not mark a generation failed unless the backend returns a terminal failure state.
- Generate three image candidates per image asset by default, then integrate the best candidate.
- Generate SFX and music through Arcane Forge backend APIs first. Avoid Web Audio synth placeholders or other code-generated audio unless the backend cannot be used, the user approves the fallback, and the fallback is documented in the plan and asset manifest.

## CLI

Use the portable CLI from the kit root:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game config init
python3 scripts/arcane_forge.py --workspace /path/to/game auth login --email user@example.com
python3 scripts/arcane_forge.py --workspace /path/to/game project ensure --name "Game Name" --description "Short description"
```

Default backend:

```text
https://arcane-forge-service.dev.arcaneforge.ai/
```

Configuration can come from shell env vars or from `.arcane-forge/agent.env` inside the game workspace.

## Build Mode Checklist

1. Inspect existing docs and source code.
2. Write `docs/build_plan/<plan_title>.md` with code tasks, asset tasks, integration order, risks, and verification.
3. Ensure an Arcane Forge project exists.
4. Generate missing image/SFX/music assets through the backend.
5. Poll until completed, download files into the workspace, and update `docs/asset_manifest.json`.
6. Integrate assets into code.
7. Run the repo's relevant build/check command.
8. Verify playability and completeness against the GDD or approved plan.
9. For web builds, run Playwright, capture per-scene screenshots, and record the session when supported.
10. Put all test artifacts from each run under `test_result/<timestamp>_<iteration-name>/`.
11. Update `docs/feature_status.md` with verification results and artifact paths when available.

## Reskin Checklist

Copy the source game to the target directory, excluding `.git`, `node_modules`, `build`, `dist`, `.dart_tool`, and other generated caches. Write the new theme docs and `docs/build_plan/<plan_title>.md` before generating replacement assets.

## Game Mutation Checklist

A game mutation is a variation of an existing game that shares at least one meaningful concept with the source game, such as core loop, theme, mechanisms, progression, controls, or visual language, while giving players a new experience.

Before building a mutation:

1. Inspect the source game docs, code, and playable state.
2. Draft `docs/delta_pitch.md` with shared concepts, proposed changes, new player experience, scope, and acceptance criteria.
3. Discuss and revise the delta pitch until the user explicitly approves it.
4. Draft `docs/delta_gdd.md` with inherited systems, changed systems, controls, content, art/audio deltas, technical deltas, and acceptance criteria.
5. Discuss and revise the delta GDD until the user explicitly approves it.
6. Only after both approvals, proceed with the normal build checklist and a new build plan.
