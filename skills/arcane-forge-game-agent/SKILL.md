---
name: arcane-forge-game-agent
description: Use when designing, building, iterating, reskinning, or generating assets for Arcane Forge game workspaces. The skill makes the agent write design docs under docs/, save a build plan before implementation, edit game code directly, and call Arcane Forge backend APIs through the portable CLI for projects, images, SFX, and music.
metadata:
  short-description: Build Arcane Forge games with docs, plans, and backend asset APIs
---

# Arcane Forge Game Agent

Use this skill for Arcane Forge game workspaces where the agent replaces the GUI flow. The agent designs with the user directly, writes docs locally, edits game code directly, and uses the Arcane Forge backend only for project and asset services.

## Required References

Read only what the task needs:

- `references/workflows.md` for design, build, iterate, add-mechanic, and reskin workflows.
- `references/docs-contract.md` before creating or changing workspace docs.
- `references/backend-api.md` before calling Arcane Forge APIs directly or through the CLI.

## Hard Rules

- Save design material in the game workspace under `docs/`.
- In build mode, write a new plan under `docs/build_plan/<plan_title>.md` before generating assets or editing code. Use a concise kebab-case title that reflects the task.
- After every build, verify the game is playable and complete against `docs/gdd.md` or the currently approved plan. Do not treat a build as done if core gameplay, win/loss flow, controls, or required content are missing.
- For web builds, run a Playwright browser test after each build. Capture screenshots for each reachable scene and record the session when the local tooling supports it.
- Every time you run tests or playtests, put all generated test artifacts under `test_result/<timestamp>_<iteration-name>/`, including screenshots, HTML/JUnit reports, traces, logs, and videos. Use a local timestamp such as `20260512-143022` and a concise kebab-case iteration name. Create the directory before the test run and configure the test tool to write there whenever possible; otherwise move artifacts there immediately after the run.
- Keep code generation in the active agent. Do not route code changes through the Arcane Forge design assistant or embedded opencode for v1.
- Use `scripts/arcane_forge.py` for repeatable backend calls whenever possible.
- Keep `docs/asset_manifest.json` current when assets are planned, generated, downloaded, integrated, replaced, or abandoned.
- Treat image generation as slow asynchronous work. Do not assume failure just because it takes several minutes.
- Generate three image candidates per image asset by default, then choose the best result for integration.
- Generate SFX and music through Arcane Forge backend APIs by default. Do not substitute code-generated Web Audio tones, synth loops, or placeholder audio unless the backend is unavailable, the user explicitly asks for a fallback, and the fallback is recorded in the plan and asset manifest.

## Quick Start

From this skill directory, or from the portable kit root:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game config init
python3 scripts/arcane_forge.py --workspace /path/to/game auth login --email user@example.com
python3 scripts/arcane_forge.py --workspace /path/to/game project ensure --name "Game Name" --description "Short description"
```

The default backend is `https://arcane-forge-service.dev.arcaneforge.ai/`.

## Operating Modes

- **Design**: interview the user, resolve gameplay and content decisions, create/update docs, and add intended assets to the manifest.
- **Build**: inspect repo and docs, save `docs/build_plan/<plan_title>.md`, ensure a backend project, generate/download assets, integrate them into code, then update docs and manifest.
- **Iterate**: update design docs and build plan first, then make targeted code and asset changes.
- **Reskin**: copy the source game to a new directory excluding dependency/build/cache folders, write theme docs and build plan, then regenerate only theme-dependent assets.
- **Mutation**: create a variation of an existing game that shares at least one meaningful element, such as core loop, theme, mechanisms, or visual language, while giving players a new experience. Draft `docs/delta_pitch.md` and get user approval, then draft `docs/delta_gdd.md` and get user approval before entering the normal build workflow.

## Auth And Config

Use workspace-local config when available:

- `.arcane-forge/agent.env` for local non-secret config and optional credentials.
- `.arcane-forge/auth.json` for Supabase tokens created by `auth login`.

Do not persist plaintext passwords. Prefer interactive password prompt, `SUPABASE_PASSWORD`, or `--password-stdin`.
