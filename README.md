# Arcane Forge Agent Kit

Give your coding agent a game-specific workflow for research, design, implementation, assets, and playtesting. Keep using your existing agent and game workspace; the skill adds Arcane Forge guidance and service helpers.

This README is the canonical setup guide. For a local browser view, open [README.html](README.html).

## What the skill adds

- Research and gameplay-video analysis, with source evidence separated from inference and new design ideas.
- Human-led design, or an explicitly delegated design/build/test loop through a playable result ready for human review.
- Local design memory, build plans, asset manifests, and conflict-aware document/context sync with Arcane Forge.
- Helpers for image generation/import, SFX, music, and resource comments, plus a browser-playtest template with screenshots, recording, and review reports.

The agent operates the helpers. You provide ideas, clips, preferences, and a destination in conversation. Installing the skill does not connect accounts or grant permission to generate assets, publish a game, or overwrite remote work.

## Ask your agent to install it

Copy this prompt into your existing coding agent:

```text
Install the Arcane Forge game-agent skill from
https://github.com/arcane-forge-ai/arcane-forge-agent-kit

Read the repository README and review the skill first. Install the complete
skills/arcane-forge-game-agent directory, including scripts, references, and
assets, using your agent's documented skill mechanism. Preserve any existing
installation before replacing it. Do not install only SKILL.md.

Verify that the skill is discoverable, its bundled helpers run, and its
supporting files are present. Use an isolated environment for optional
dependencies. Ask which game workspace to configure if none is selected.
Check local configuration without printing credentials. If service access
is missing, explain what is needed and offer a private local credential file
for me to fill in an editor; never ask me to paste secrets into chat.

Do not run paid generation/video calls, create remote projects, change remote
documents, or publish anything during setup. Report the installation path,
checks performed, missing prerequisites, and what has not been verified live.
```

## Install the whole directory

The installable unit is [skills/arcane-forge-game-agent](skills/arcane-forge-game-agent/): `SKILL.md`, `scripts/`, `references/`, and `assets/`. It is self-contained; root-level `scripts/arcane_forge.py` and `references/` are maintained mirrors for checkout users.

| Agent | Native installation guidance | Verification in this kit |
| --- | --- | --- |
| Codex | [Official skills and skill-installer docs](https://learn.chatgpt.com/docs/build-skills). Ask `$skill-installer` to install the directory from this repository, or use the Makefile below. | Reference setup path; isolated local installation and offline helpers are tested. |
| Claude Code | [Official skills docs](https://code.claude.com/docs/en/skills). Use its documented folder-based skill installation. | Packaged for agent-assisted setup; a full Claude Code workflow has not been verified. |
| OpenCode | [Official skills docs](https://opencode.ai/docs/skills/). Use its documented folder-based skill installation. | Packaged for agent-assisted setup; a full OpenCode workflow has not been verified. |

For a local Codex installation, from this checkout:

```bash
make install-skill
# Optional: choose a project or host-specific skills directory.
make install-skill SKILLS_DIR=/path/to/.agents/skills
```

The default is `~/.agents/skills`, following current Codex documentation. For an older installation, select its actual directory with `SKILLS_DIR`; an explicit `CODEX_HOME` override retains the kit's previous `$CODEX_HOME/skills` behavior. Installation refuses to merge into an existing skill. `make reinstall-skill` backs it up outside the scanned skills directory before replacing it. Caches, credentials, dependencies, and test artifacts are excluded.

Check discovery in your agent after installation. Codex detects skill changes automatically; if it does not appear, start a new session or restart when convenient. Installation success and a verified game-building workflow are separate checks. These are local skill-folder instructions; this repository does not provide a marketplace plugin or universal one-click installer.

## Connect only the services you need

Local design and planning need no service credentials. The core Arcane Forge CLI uses Python 3.12+ and the standard library.

For Arcane Forge projects, sync, or assets, you need an account, an accessible service endpoint, and permission for the selected project. The helper defaults to `https://arcane-forge-service.dev.arcaneforge.ai/`; override `ARCANE_FORGE_API_BASE_URL` for another configured deployment. Get the matching `SUPABASE_URL` and public `SUPABASE_ANON_KEY` from your deployment operator, then let the agent help with login. Existing bearer-token configuration is also supported. Never use a service-role key. See the [authentication/API reference](references/backend-api.md).

The agent can initialize ignored workspace configuration under `.arcane-forge/`. Login tokens are stored in `.arcane-forge/auth.json`; use a password prompt or stdin instead of saving a plaintext password. `auth status` checks local token state; it does not prove live access. `config status` reports optional Doubao configuration and local AF credential presence. Missing Doubao setup does not block work that needs no video analysis.

Gameplay-video analysis additionally needs an Ark/Doubao key with access to the configured Seed Pro model, `ffmpeg`/`ffprobe`, and an isolated Python environment with `scripts/video-requirements.txt`. Browser playtesting needs Node.js, Playwright, and a compatible browser in the copied harness. The agent should check these only when needed. See [research/video setup](references/research-and-video.md) and [browser testing](references/automated-game-testing.md).

Generation and live video analysis may consume provider usage or service quota. Configuration checks are local; live entitlement, deployed endpoint support, and a fresh account's complete workflow must be verified separately. No paid calls are part of the release checks.

## Try it

- “Help me design a game in this workspace. Start by discussing the core loop.”
- “Analyze this gameplay clip and suggest original variations. Stop before building.”
- “Choose an original direction within this brief, then design, build, and playtest it in this folder. Hand it back for my playtest.”

For contributors: install `tests/requirements.txt` in an isolated environment, run `python -m pytest tests --basetemp test_result/<local-timestamp>_checks/tmp`, and keep reports in that same run directory. Render Markdown companions with `skills/arcane-forge-game-agent/scripts/render_docs.py`. Keep the root CLI/references byte-identical to their bundled copies. Test artifacts, local environments, credentials, and recovery archives stay out of Git.
