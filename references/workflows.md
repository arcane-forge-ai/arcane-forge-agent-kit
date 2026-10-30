# Arcane Forge Workflows

## Entry Points And Execution Authority

Use `research-and-video.md` for research or a supplied clip. Research returns sources and directions; video analysis returns a reverse GDD and original variation options. An original idea can start Design directly. Do not force candidate counts, scoring, or a reference-clone implementation.

Interactive work follows the human approval gates below. Only an explicit user delegation to choose and complete the loop enables `end-to-end.md`: make in-brief creative choices, record `agent_decisions`, and continue to human-playtest readiness without intermediate design approvals. Do not interpret a scheduled invocation or an attached video as delegation. Users do not operate the CLI; the agent translates conversation into internal helper calls.

## Design Mode

Use when starting a new game or filling missing design docs.

1. Inspect any existing `docs/` files and source code.
2. Check `.arcane-forge/project-context.json` and `docs/design_memory.md` when present.
3. Pull remote docs first when Arcane Forge auth/project config is available and the user is continuing existing service-backed work.
4. If interactive design is new or underspecified, run an alignment conversation before canonical docs. In explicitly delegated work, choose a coherent direction after setup instead of pausing for creative approval.
5. Interactive choices require user approval. Delegated naming, fantasy, mode/platform, scope, mechanics, art, and build target may be agent-selected within the brief, but remain pending human review.
6. Facilitate the user with clarify, brainstorm, refine, and document modes. Give concrete ideas before asking many questions when the user asks for inspiration.
7. Interactively clarify loop, controls, art/audio, platform, and success criteria. Under delegation, select and document missing creative details; still ask for missing destination, credentials, permissions, or out-of-scope decisions.
8. Save confirmed decisions under `docs/` using the docs contract, and update project context with durable facts, decisions, preferences, open questions, rejected ideas, and active document target.
9. Push human-approved docs or labeled delegated working docs after meaningful milestones. Do not push `agent_decisions` as confirmed project context.
10. Add planned image, SFX, and music needs to `docs/asset_manifest.json` only after the design direction is stable enough for asset planning.
11. Do not call the Arcane Forge game-design assistant.

Before writing a full `docs/gdd.md`, make sure these items are user-provided, approved, or explicitly selected under delegation (a requested speculative draft instead labels them unconfirmed):

- Working title or title policy.
- Core premise.
- Primary mode/platform.
- Core loop or signature mechanic.
- Scope and tone.

If these are missing, create a conversation response or a short design brief/questions list, not a polished full GDD.

## Project Context And Doc Sync

Use when the user wants continuity with Arcane Forge Studio, web, service docs, or previous design-agent work.

1. Initialize local config when needed with `python3 scripts/arcane_forge.py --workspace <game> config init`.
2. Check local context with `python3 scripts/arcane_forge.py --workspace <game> context status`.
3. Update context local-first. Use `.arcane-forge/project-context.json` as the machine store and `docs/design_memory.md` as the human mirror.
4. Check remote project context when configured with `python3 scripts/arcane_forge.py --workspace <game> context status --project-id <id> --remote`.
5. Pull remote project context before major design continuation with `context pull`. Merge it local-first into `.arcane-forge/project-context.json` and `docs/design_memory.md`.
6. Push only approved/confirmed local context with `context push`. It skips duplicates and reports local-only `open_questions` and `agent_decisions`; delegated working choices are never automatically confirmed remotely.
7. When local and remote context disagree, run `context diff --project-id <id>`, inspect local docs/context and remote entries, then write a reconcile plan with `create`, `update`, `delete`, and `keep` decisions.
8. Apply a reviewed reconcile plan with `context apply-plan --project-id <id> --input reconcile-plan.json`. If the plan deletes remote entries, require explicit approval and pass `--allow-delete`.
9. Treat current Codex session context as Codex-managed. Keep durable open questions in `.arcane-forge/project-context.json` and `docs/design_memory.md`; do not try to mirror normal Codex session state into Studio session-context APIs.
10. Only when explicitly continuing or importing an old Studio session, read session context with `context session-get --session-id <session_id>` or pull it into local memory with `context session-pull`.
11. Extract Studio/service session knowledge when explicitly needed with `context extract-session --session-id <session_id>`, then inspect pending knowledge in the app or service flow before treating it as confirmed project context.
12. Check remote doc state with `python3 scripts/arcane_forge.py --workspace <game> docs status --project-id <id>`.
13. Pull before major document edits with `docs pull` unless local conflict status needs user review first.
14. Push human-approved docs or labeled delegated working docs with `docs push`. Keep authorship and human-review status visible.
15. If status reports `needs_review`, inspect local and remote versions and ask the user which source should win or whether to merge manually. Never overwrite conflicts silently.

Context reconcile plan shape:

```json
{
  "operations": [
    {"op": "create", "type": "decision", "content": "Use local two-player first."},
    {"op": "update", "entry_id": "mem_123", "content": "Keep chess rules legible."},
    {"op": "delete", "entry_id": "mem_456"}
  ],
  "local_context": {
    "open_questions": [
      {"question": "Should bribe gold transfer to the opponent?", "priority": "medium"}
    ]
  }
}
```

## Build Mode

Use when turning docs into a playable game or finishing an existing game.

1. Inspect docs and implementation state.
2. Write `docs/build_plan/<plan_title>.md` before code or asset generation.
3. Ensure an Arcane Forge project exists or load `ARCANE_FORGE_PROJECT_ID`.
4. Generate missing assets with backend APIs.
5. Poll generations, download completed files, and record local paths in the manifest.
6. Integrate assets and code directly in the game repo.
7. Run the repo's build/check command.
8. Verify against the human-approved design or documented delegated working design, not merely a successful compile.
9. For web builds, follow `references/automated-game-testing.md`: derive a game-specific Playwright/VLM playtest from the docs and source, run deterministic runtime/state/UI checks, capture screenshots at critical events, play long enough to exercise progression, and record the session when Playwright or equivalent local browser tooling is already available. If recording is skipped or fails, record the exact reason in the report and final summary.
10. Put all test artifacts from each run under `test_result/<timestamp>_<iteration-name>/`, including screenshots, reports, traces, logs, and videos.
11. At handoff, ask for feedback on stable finding IDs. In delegated work, save intermediate reports and keep repairing/retesting until ready or genuinely blocked; do not wait after every report. Preserve any received feedback in the repo-local calibration files.
12. Update `docs/feature_status.md` and `docs/asset_manifest.json` with verification results and artifact paths when available.

Each `docs/build_plan/<plan_title>.md` file must include:

- Goal and acceptance criteria.
- Code tasks.
- Asset tasks with prompt/source docs.
- Integration order.
- Risks and fallback choices.
- Verification commands, manual checks, expected automated browser playtest coverage for web builds, visual/VLM review checkpoints, planned video capture method and skip criteria, and the playable-complete criteria from the GDD or current plan.
- The planned test artifact directory name under `test_result/<timestamp>_<iteration-name>/`.
- Expected post-report feedback prompt and whether existing `docs/test_preferences.md` or `docs/playtest_feedback.json` should calibrate subjective judgments.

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
3. Interactively obtain pitch approval; under explicit end-to-end delegation, record the agent's selection and rationale instead.
4. Draft `docs/delta_gdd.md` from that pitch, including inherited/changed systems, controls, content, art/audio deltas, progression, and acceptance criteria.
5. Interactively obtain Delta-GDD approval; under delegation, mark the complete working design pending human review.
6. After both interactive approvals or both documented delegated selections, proceed through Build with a new build plan.

Never skip the mutation documents. Interactive work waits for both approvals; explicit delegation removes the pauses, not the documentation or final human playtest gate. Analyze reference games without first implementing an exact clone.

## Delta-GDD Mutation Drafting

Use this output shape when the user asks for a mutation design, mutation brief, or stronger variant proposal.

1. Inspect the source game docs, code map, feedback summaries, and current playable state.
2. Identify which mutation brief(s) or improvement goals the proposal covers.
3. Draft `docs/delta_pitch.md` first. Include shared concepts, proposed changes, intended new player experience, target scope, acceptance criteria, and approval status.
4. After interactive pitch approval or documented delegated selection, draft `docs/delta_gdd.md` with:
   - New features.
   - Modified features with before-to-after notes.
   - Removed or deprecated features.
   - Balance table diff when values change.
   - Art asset requests.
   - SFX and music requests.
   - Up to five open questions requiring human designer judgment.
5. Store human-approved choices in `design_decisions`; agent choices belong in `agent_decisions`. Agent-rejected alternatives belong in the run/design rationale, not user `rejected_ideas`.
6. Enter Build after both interactive approvals or complete delegated working docs.

## Gap Resolution

Use when the user asks how to solve a design gap, improve an existing game, or make an informed design decision.

1. Inspect docs, code, feature status, project context, and any available knowledge-base evidence.
2. State the gap, its severity, and why it matters to player experience.
3. Present 2-3 viable approaches. For each, include overview, pros, cons, implementation complexity, estimated impact, and risk.
4. Recommend one approach with clear rationale grounded in constraints and current implementation.
5. Define immediate next steps, validation checks, metrics or playtest signals, and up to three open questions.
6. Persist accepted decisions in the relevant design doc and `.arcane-forge/project-context.json`.

## Reskin Or Retheme

1. Create a new target directory from the source game.
2. Exclude `.git`, dependencies/build caches, `.env` files, `.arcane-forge/agent.env`, `.arcane-forge/auth.json`, and source-project service pointers. Never copy credentials or accidentally sync the new game into the source project.
3. Write theme docs under `docs/`.
4. Write `docs/build_plan/<plan_title>.md`.
5. Regenerate only theme-dependent assets unless mechanics change.
6. Integrate replacement assets and update the manifest.

If the reskin or retheme is intended as a game mutation, follow the Game Mutation approval workflow before this checklist.

## Web Build Automated Playtest

For Phaser, Flutter web, Vite, or any other browser-playable build:

1. Read the game docs and relevant source before writing the test. Identify controls, objective, core loop, progression, upgrades/rewards, win/loss or completion states, expected UI surfaces, and intended art scale.
2. If those facts cannot be discovered, ask the user or developer for the missing test contract before relying on random input.
3. Create `test_result/<timestamp>_<iteration-name>/` before the run. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name.
4. Use Playwright to load the game in a real browser, configuring screenshots, reports, traces, and videos to write into that directory when Playwright or equivalent local browser tooling is already available. Do not install extra system software only for recording; if the existing browser tooling cannot record, capture the exact skip or failure reason.
5. Prefer a simple goal-directed play policy derived from the docs and runtime state over random movement. The run must reach a representative deeper state, not just menu -> first gameplay -> failure.
6. Capture screenshots at every critical event: loading/menu, first gameplay, UI-heavy gameplay, progression or upgrade moments, dense gameplay, boss/special encounter when applicable, win/loss or completion, and any bug candidates.
7. Run deterministic checks for boot/runtime errors, scene transitions, controls, game state, DOM/HUD geometry, text bounds/readability signals, asset presence, and coverage goals.
8. Run a screenshot-based visual review, using a VLM when available, for overlaps, occlusion, unreadable text, unsafe UI placement, placeholder/low-effort assets, visual hierarchy, and polish concerns. Include subjective art/readability warnings in the report even when the build passes.
9. Use assisted state changes only when natural play cannot reach a required event within budget. Label assisted coverage clearly and do not claim it proves the natural gameplay balance.
10. Record video by default when Playwright or local browser tooling already supports it without destabilizing the run. Screenshots remain required as supplemental checkpoint evidence, not as a silent replacement for video.
11. Ensure every playtest report includes either video artifact paths or an explicit video skip/failure reason, and mention the same in the final user-facing summary.
12. Move any artifacts created elsewhere into the same run directory immediately after the test.
13. Save or reference the run directory in the build plan or `docs/feature_status.md`.
14. Ask for speech-friendly feedback at the final handoff or genuine blocker. During delegated repair iterations, retain reports and continue; save received preferences in the existing calibration files.
15. Treat blank canvas, missing assets, broken controls, unreachable required scenes, missing completion states, objective visual overlap corroborated by screenshot/geometry, or unreadable required UI as build blockers unless the approved plan explicitly defers them.

## Asset Generation Order

Prefer this order for readability and faster integration:

1. Core player/enemy/world images.
2. UI and secondary images.
3. SFX tied to moment-to-moment interactions, generated through Arcane Forge backend APIs.
4. Music loops and longer ambience, generated through Arcane Forge backend APIs.

Use existing local assets when they already match the docs.

## Audio Generation

Use Arcane Forge SFX and music generation as the default path for planned audio. Code-generated Web Audio tones, synth loops, or other local placeholder audio are allowed only when the backend is unavailable and the user explicitly approves a temporary fallback. When a fallback is used, record the reason, replacement plan, and affected manifest entries in the current build plan.

## Image Generation Latency And Candidates

Image generation can take several minutes, especially when the upstream provider is slow. Agents should poll patiently and rely on backend terminal states instead of guessing from elapsed time.

For each image asset, generate three candidates by default. Review the candidates against the art doc and asset requirements, mark the selected candidate as favorite when useful, download it, and integrate that selected file. Keep non-selected candidates in backend history unless the user asks for cleanup.

## External Image Upload And Comments

Use external upload when the image was authored locally, generated through another provider, or imported from project history.

1. Preserve any available generation prompt in a local prompt file or version-1 upload manifest.
2. Run `image upload --name` for a new logical asset, `--asset-id` for an existing asset, or `--generation-id` to retry a registered generation.
3. For batches, run `image upload-manifest --dry-run` first. Review decoded format/dimensions, hashes, duplicate-key checks, project membership, and referenced asset ownership.
4. Execute the manifest to a new append-only result ledger. Resume only with `--resume-from`; do not edit the input manifest or an earlier ledger.
5. Update `docs/asset_manifest.json` when the imported asset is part of the game workspace's planned asset set.

Use `comments list/add/edit/delete` for project and resource discussion. Treat comments as collaboration evidence, not approved design truth. Only promote a comment into `.arcane-forge/project-context.json`, `docs/design_memory.md`, a GDD, or another canonical document after explicit human confirmation.
