---
name: arcane-forge-game-agent
description: Research, reverse-design gameplay videos, design, build, iterate, reskin, sync, and generate assets for Arcane Forge games. Use human-led design by default; when the user explicitly delegates the complete loop, choose and build within their brief through human-playtest readiness. Users converse with the agent; portable helpers handle Doubao video understanding and Arcane Forge APIs internally.
metadata:
  short-description: Build and sync Arcane Forge games with docs, context, plans, and backend asset APIs
---

# Arcane Forge Game Agent

Use this skill for Arcane Forge game workspaces where the agent replaces or complements the GUI flow. The agent designs with the user directly, preserves project context locally, writes docs locally, syncs docs to Arcane Forge service when configured, edits game code directly, and uses the Arcane Forge backend for project, document, and asset services.

## Conversation And Delegation

Users supply ideas, clips, preferences, and destinations in conversation, not helper commands. Never ask them to operate this CLI or paste credentials into chat. Research-only, video-only, and design-only requests do not authorize building.

Interactive design is the default. An explicit request to choose a direction and complete the design/build/test loop authorizes agent-selected creative decisions within that brief, without intermediate design-approval pauses. Record the user's delegation and requested endpoint; a scheduled invocation, an attached clip, or a vague idea alone is not delegation. Label agent choices as pending human review, never human-approved. Delegation does not authorize publication, destructive conflict resolution, provider substitution, or scope expansion.

Before creating project files, resolve the destination the user selected: an exact folder, a parent directory for a new game, or an explicit "use this workspace." Ask when missing/ambiguous; unattended work returns `needs_configuration`. Check existing contents and permissions; do not overwrite another project. No personal directory defaults.

## Required References

Read only what the task needs:

- `references/research-and-video.md` for discovery, reference clips, reverse GDDs, portable dependencies, and local credential setup.
- `references/end-to-end.md` when the user explicitly delegates work through a playable game, or when resuming that work.
- `references/gda-v2-design-facilitation.md` before any design facilitation, new game concept, GDD drafting, brainstorming, project-context, or Arcane Forge Studio continuity work.
- `references/workflows.md` for design, build, iterate, add-mechanic, and reskin workflows.
- `references/docs-contract.md` before creating or changing workspace docs.
- `references/automated-game-testing.md` before web-game verification, visual QA, long playtests, or creating Playwright/VLM test plans.
- `references/backend-api.md` before calling Arcane Forge APIs directly or through the CLI.

## Hard Rules

- Save design material in the game workspace under `docs/`.
- In interactive design, the human owns creative choices: do not settle naming, fantasy, mode, scope, tone, mechanics, art, or build target without their input/approval. Under explicit end-to-end delegation, select these within the brief and record them in local `agent_decisions`, not confirmed facts or human-approved `design_decisions`.
- For a new interactive design, start with discussion rather than a full GDD on the first turn. Under explicit end-to-end delegation, resolve setup first, then choose and document the design without additional approval turns. A speculative-draft request permits a labeled draft, not implementation.
- Interactive working titles remain unconfirmed. Delegated working titles may be selected by the agent and must retain pending-human-review attribution.
- Persist durable project context in `.arcane-forge/project-context.json` and maintain the human-readable mirror `docs/design_memory.md` when design facts, decisions, preferences, open questions, rejected ideas, or active document targets change.
- Sync durable project context through `/api/v2/design-agent/projects/{project_id}/project-context` when auth and project config are available. Use an explicit reconciliation plan for semantic adds, updates, overrides, and deletes; never delete or overwrite remote context silently. Keep durable open questions in local memory/docs. Treat Codex session context as Codex-managed, and use Studio session-context endpoints only when explicitly importing or inspecting an old Studio session.
- Pull remote design docs before major design-document edits when Arcane Forge auth and project config are available. Push human-approved docs or clearly labeled delegated working-design docs after meaningful milestones. Do not promote local `agent_decisions` into confirmed service context. Never overwrite conflicts silently.
- In build mode, write a new plan under `docs/build_plan/<plan_title>.md` before generating assets or editing code. Use a concise kebab-case title that reflects the task.
- After every build, verify against the human-approved design or explicitly delegated working design. Do not treat a build as done if core gameplay, win/loss flow, controls, or required content are missing. Delegated work continues through repairs and retesting to `awaiting_human_playtest`, or reports a genuine blocker; compilation alone is not completion.
- For web builds, run an automated browser playtest after each build using `references/automated-game-testing.md`: read the game docs and source first, derive a game-specific test plan, combine deterministic checks with screenshot/VLM visual review, cover the core loop deeply enough to exercise progression, and record natural versus assisted coverage. When Playwright or equivalent local browser tooling is already available, video recording is required by default; if video is not captured, the report and final summary must state the exact skip or failure reason. When a new Playwright harness is needed, start from `assets/browser-test-harness/` and customize only the config, play policy, and optional runtime bridge for the target game.
- Ask for feedback on stable finding IDs at the human handoff. During delegated work, retain intermediate reports and continue fixes without waiting after each report. Preserve received preferences in `docs/test_preferences.md` and `docs/playtest_feedback.json`; never suppress deterministic blockers.
- Every time you run tests or playtests, put all generated test artifacts under `test_result/<timestamp>_<iteration-name>/`, including screenshots, HTML/JUnit reports, traces, logs, videos, and explicit video skip/failure metadata when recording is unavailable. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name. Create the directory before the test run and configure the test tool to write there whenever possible; otherwise move artifacts there immediately after the run.
- Keep code generation in the active agent. Do not route code changes through the Arcane Forge design assistant or embedded opencode for v1.
- Use `scripts/arcane_forge.py` for repeatable backend calls whenever possible.
- Keep `docs/asset_manifest.json` current when assets are planned, generated, downloaded, integrated, replaced, or abandoned.
- Pair generated Markdown documents with dark HTML using the internal `scripts/render_docs.py` helper. Keep credentials, raw request bodies, and base64 media out of docs, reports, sync, and generated game code.
- Use Doubao Seed Pro for all video-understanding calls; never substitute sampled stills or another model. The host agent performs research/design/code directly. Spending caps and scheduling are not implemented by this skill.
- When an image is generated outside Arcane Forge, preserve the prompt in a local prompt file or version-1 import manifest, then use `image upload` or `image upload-manifest`. Retry a registered failure with its existing generation ID instead of silently registering a duplicate.
- Treat project and resource comments as discussion only. Do not promote a comment into project context, design memory, or canonical docs without explicit human confirmation.
- Treat image generation as slow asynchronous work. Do not assume failure just because it takes several minutes.
- Generate three image candidates per image asset by default, then choose the best result for integration.
- Generate SFX and music through Arcane Forge backend APIs by default. Do not substitute code-generated Web Audio tones, synth loops, or placeholder audio unless the backend is unavailable, the user explicitly asks for a fallback, and the fallback is recorded in the plan and asset manifest.

## Quick Start

These are agent-only implementation examples, never a user setup checklist. Resolve the installed skill directory rather than assuming a machine-specific checkout. From that directory, or from the portable kit root:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game config init
python3 scripts/arcane_forge.py --workspace /path/to/game config status
python3 scripts/arcane_forge.py --workspace /path/to/game auth login --email user@example.com
python3 scripts/arcane_forge.py --workspace /path/to/game project ensure --name "Game Name" --description "Short description"
python3 scripts/arcane_forge.py --workspace /path/to/game docs status --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context status
python3 scripts/arcane_forge.py --workspace /path/to/game context pull --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context push --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context diff --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context apply-plan --project-id 123 --input reconcile-plan.json
python3 scripts/arcane_forge.py --workspace /path/to/game image upload-manifest --input imports/images.v1.json --dry-run
python3 scripts/arcane_forge.py --workspace /path/to/game comments list --project-id 123 --resource-type project
```

The default backend is `https://arcane-forge-service.dev.arcaneforge.ai/`.

## Operating Modes

- **Research / Video reference**: gather sources or use native Doubao analysis, write a reverse GDD when requested, offer original directions, and stop at the requested endpoint unless more work was delegated.
- **Design**: facilitate interactively by default; under explicit delegation, choose within the brief and document agent-selected working decisions separately from human approval.
- **Sync**: compare local docs/context with Arcane Forge service, pull before major edits, push human-approved or labeled delegated working docs, and stop on conflicts. Pending agent decisions remain local-only.
- **Build**: inspect repo and docs, save `docs/build_plan/<plan_title>.md`, ensure a backend project, generate/download assets, integrate them into code, then update docs and manifest.
- **Iterate**: update design docs and build plan first, then make targeted code and asset changes.
- **Reskin**: copy the source game to a new directory excluding dependency/build/cache folders, write theme docs and build plan, then regenerate only theme-dependent assets.
- **Mutation**: create a meaningfully different experience from a reference or existing game. Keep the Delta Pitch and Delta GDD. Interactive work requires both approvals; explicit end-to-end delegation permits agent selection and build after documenting both as pending human review. No reference-clone implementation is required.

## Auth And Config

Use workspace-local config when available:

- `.arcane-forge/agent.env` for local non-secret config and optional credentials.
- `.arcane-forge/auth.json` for Supabase tokens created by `auth login`.

Do not persist plaintext passwords. Prefer interactive password prompt, `SUPABASE_PASSWORD`, or `--password-stdin`.

For Doubao, the helper consumes `ARK_API_KEY` (`DOUBAO_API_KEY` alias) from the user-selected env file, the workspace env file, or its process environment. To offer no-terminal setup, run `config init --credentials-file`, open the returned local file in an editor if available, and ask the user to fill it there. Do not print the file. `config status` checks configuration only, not live entitlement. See the research/video reference for source precedence and live analysis.
