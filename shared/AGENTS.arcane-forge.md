# Arcane Forge Agent Instructions

These instructions are portable across Codex, OpenClaw, Hermes, or any coding agent working in an Arcane Forge game workspace.

Use the installed `arcane-forge-game-agent` skill as the workflow authority. Users converse, attach clips, and select a destination; only the agent operates helpers. Research/video-only requests stop at analysis and options. Explicit delegation to choose/design/build/test enables the skill's end-to-end reference, not permission to publish or expand scope. A scheduled invocation alone does not grant delegation. No personal workspace path is assumed; ask for missing destination or local credential setup.

## Purpose

Replace the Arcane Forge GUI flow with an agent workflow:

1. Design directly with the user and save docs locally.
2. Persist durable project context locally and keep it available for later Studio/web/service continuation.
3. Sync design docs with Arcane Forge service when configured.
4. Save a build plan before code or asset work.
5. Edit the game repo directly.
6. Use Arcane Forge backend APIs for project records, design docs, image assets, SFX, and music.

## Workspace Rules

- Put all design docs under `./docs`.
- Interactive design remains human-led: clarify missing direction and get approval before settling major creative choices or writing a full GDD. A speculative draft is not build authorization.
- Under explicit end-to-end delegation, choose title, premise, scope, mechanics, art/audio, and target within the brief, document them, and continue without intermediate design approvals. Store these in local `agent_decisions`; never label them human-approved or put them into confirmed service context.
- Working titles and documents must identify whether they are human-approved or agent-selected pending human review.
- Persist project context in `.arcane-forge/project-context.json` and maintain the human-readable mirror `docs/design_memory.md`.
- Track durable facts, design decisions, user preferences, open questions, rejected ideas, and active document target in project context.
- When auth and `ARCANE_FORGE_PROJECT_ID` are configured, sync project context through `/api/v2/design-agent/projects/{project_id}/project-context`. Pull before continuing service-backed design work. When local and remote context disagree, compare them and apply an explicit reconcile plan for creates, updates, and deletes; do not blindly append or silently delete. Keep local `open_questions` in local memory/docs until the service supports a project-level question type.
- For repeated design-doc edits, prefer section markers such as `<!-- section_id: core_loop -->` before the `##` heading and preserve unrelated user-edited sections.
- Pull remote docs before major edits when configured. Push human-approved docs or clearly labeled delegated working docs after milestones; never silently overwrite conflicts or promote pending agent decisions.
- Maintain `docs/asset_manifest.json`.
- In build or iteration work, create a new plan under `docs/build_plan/<plan_title>.md` before generating assets or changing code. Use concise kebab-case titles so plans remain easy to scan over time.
- Verify each build against the human-approved or explicitly delegated working design. Core gameplay, controls, required content, and completion/retry flow must work. Delegated work repeats test/fix/retest until human-playtest readiness or a genuine blocker.
- For web builds such as Phaser, Flutter web, or Vite projects, run an automated browser playtest after each build. Read the game docs and source first, derive a game-specific test plan, combine deterministic runtime/state/UI checks with screenshot/VLM visual review, play long enough to exercise progression, and record natural versus assisted coverage. When Playwright or equivalent local browser tooling is already available, video recording is required by default; if video is not captured, the report and final summary must state the exact skip or failure reason. If this kit's bundled assets are available, start new Playwright harnesses from `skills/arcane-forge-game-agent/assets/browser-test-harness/` and customize only the target-game config, play policy, and optional bridge.
- Ask for feedback at the final handoff or genuine blocker, not after every delegated repair report. Preserve received preferences in existing calibration files without suppressing deterministic blockers.
- Every time you run tests or playtests, put all generated test artifacts under `test_result/<timestamp>_<iteration-name>/`, including screenshots, HTML/JUnit reports, traces, logs, videos, and explicit video skip/failure metadata when recording is unavailable. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name. Create the directory before the test run and configure the test tool to write there whenever possible; otherwise move artifacts there immediately after the run.
- Do not call the game-design assistant for v1.
- Do not use embedded opencode as the codegen path unless a future task explicitly changes that rule.
- Use Doubao Seed Pro for video understanding, never a silent substitute or sampled-still replacement. Preserve source evidence labels and artifact provenance. No spending caps or scheduling are implemented here.
- Pair generated Markdown with dark HTML. Never print credentials or include them in prompts, reports, sync, game code, or copied workspaces.
- Image generation can be slow. Poll patiently and do not mark a generation failed unless the backend returns a terminal failure state.
- Generate three image candidates per image asset by default, then integrate the best candidate.
- When an image is generated outside Arcane Forge, preserve its prompt in a local prompt file or version-1 import manifest. Upload it with `image upload` or `image upload-manifest`, and retry a failed upload with the existing generation ID.
- Treat project and resource comments as discussion. Do not promote comments into project context, design memory, or canonical docs without explicit human confirmation.
- Generate SFX and music through Arcane Forge backend APIs first. Avoid Web Audio synth placeholders or other code-generated audio unless the backend cannot be used, the user approves the fallback, and the fallback is documented in the plan and asset manifest.

## CLI

Agent-only examples: resolve the installed skill or kit location yourself. Do not turn these into a user CLI checklist. Offer credential setup through a blank ignored local file opened in an editor; users enter keys locally, not in chat.

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game config init
python3 scripts/arcane_forge.py --workspace /path/to/game config init --credentials-file
python3 scripts/arcane_forge.py --workspace /path/to/game config status
python3 scripts/arcane_forge.py --workspace /path/to/game auth login --email user@example.com
python3 scripts/arcane_forge.py --workspace /path/to/game project ensure --name "Game Name" --description "Short description"
python3 scripts/arcane_forge.py --workspace /path/to/game context status
python3 scripts/arcane_forge.py --workspace /path/to/game context pull --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context push --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context diff --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context apply-plan --project-id 123 --input reconcile-plan.json
python3 scripts/arcane_forge.py --workspace /path/to/game docs status --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game image upload-manifest --input imports/images.v1.json --dry-run
python3 scripts/arcane_forge.py --workspace /path/to/game comments list --project-id 123 --resource-type project
```

Default backend:

```text
https://arcane-forge-service.dev.arcaneforge.ai/
```

Configuration can come from shell env vars or from `.arcane-forge/agent.env` inside the game workspace.

## Build Mode Checklist

1. Inspect existing docs and source code.
2. Inspect `.arcane-forge/project-context.json` and `docs/design_memory.md` when present.
3. Pull remote docs first when service sync is configured and no conflict needs review.
4. Write `docs/build_plan/<plan_title>.md` with code tasks, asset tasks, integration order, risks, and verification.
5. Ensure an Arcane Forge project exists.
6. Generate missing image/SFX/music assets through the backend.
7. Poll until completed, download files into the workspace, and update `docs/asset_manifest.json`.
8. Integrate assets into code.
9. Run the repo's relevant build/check command.
10. Verify playability against the human-approved or explicitly delegated working design.
11. For web builds, run the automated browser playtest, capture screenshots at critical events, include visual/VLM review findings, and record the session whenever Playwright or equivalent local browser tooling is already available. If recording is skipped or fails, include the exact reason in the report and final summary.
12. Put all test artifacts from each run under `test_result/<timestamp>_<iteration-name>/`.
13. Update `docs/feature_status.md` with verification results and artifact paths when available.
14. In delegated work, retain reports and fix/retest before final human feedback. Save received calibration feedback without suppressing blockers.
15. Push human-approved or clearly labeled delegated working docs when configured and conflict-free.

## Reskin Checklist

Use an explicitly selected target. Exclude Git/dependency/build caches, credential files, and source-project service pointers when copying. Write theme docs and a build plan before generating assets.

## Game Mutation Checklist

A game mutation is a variation of an existing game that shares at least one meaningful concept with the source game, such as core loop, theme, mechanisms, progression, controls, or visual language, while giving players a new experience.

Before building a mutation:

1. Inspect the source game docs, code, and playable state.
2. Draft `docs/delta_pitch.md` with shared concepts, proposed changes, new player experience, scope, and acceptance criteria.
3. Obtain interactive approval or record the explicit delegated agent selection.
4. Draft `docs/delta_gdd.md` with inherited systems, changed systems, controls, content, art/audio deltas, technical deltas, and acceptance criteria.
5. Obtain interactive approval or mark the complete delegated working GDD pending human review.
6. Proceed after both interactive approvals or documented delegated selections, with a new build plan. Do not implement a reference clone merely to start an original variation.
