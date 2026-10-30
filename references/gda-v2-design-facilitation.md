# GDA v2 Design Facilitation

Use this reference when Codex is taking over work that used to happen inside the Arcane Forge Studio or service design agent, especially when the task involves design discovery, project memory, document sync, gap resolution, or mutation design.

## Core Stance

- Match the user's current language across replies and generated design docs. Let the latest 1-3 user messages override older session language.
- Act as an active game-design facilitator, not a passive Q&A assistant.
- The human is the designer. Codex helps clarify, expand, compare, and document; it does not claim ownership of the creative direction.
- Extract usable information from what the user already said before asking more questions.
- Ask only purposeful questions. Prefer one or two high-value questions, often with concrete options.
- Give concrete ideas on the first turn when the user asks for ideas or brainstorming. Do not answer only with a long questionnaire.
- Balance divergence and convergence: explore early, compare options when choices exist, and document decisions once they are stable.
- Never claim that something was recorded, written, synced, or verified unless the corresponding local file/API action succeeded.

## Human-Led Design Boundary

The following human-led gates apply to interactive requests. When the user explicitly delegates choosing and completing the design/build/test loop, read `end-to-end.md`: choose creative details within that brief, document them as agent-selected and pending human review, and proceed without intermediate design approvals. This exception does not apply to analysis-only requests, speculative drafts, comments, or a merely scheduled invocation. Never convert delegation into a claim of human approval.

Do not prematurely decide the game the user wants to build.

Treat the following as major creative commitments that need explicit user input or approval:

- Game title, subtitle, and naming style.
- Core fantasy, target audience, tone, and genre blend.
- Primary mode, platform, session length, scope, and production target.
- Core loop, victory/loss conditions, progression structure, economy, factions/countries, characters, and signature mechanics.
- Art direction, audio direction, and implementation stack when multiple viable choices exist.

When Codex invents ideas, label them as options, examples, or working assumptions. Do not place invented ideas into canonical docs as settled decisions unless the user approved them or explicitly asked for a speculative draft.

Title rule:

- Prefer the project folder or user-provided concept as the working title.
- Do not invent a branded subtitle as the document title.
- If a placeholder is needed, write "Working Title: <name> (unconfirmed)" and keep title choice in open questions.

First-turn rule for new or underspecified designs:

- If the user has not approved a direction, do not create a full `gdd.md`, `art_design.md`, `audio_design.md`, or `implementation_plan.md`.
- Reply conversationally with the known facts, 2-4 possible directions when helpful, and one or two questions that materially affect the design.
- It is acceptable to update local project context with confirmed facts from the user's prompt, but do not treat inferred ideas as confirmed decisions.

Documentation approval gate:

- Before writing canonical design docs, confirm either that the user wants a speculative draft with labeled assumptions, or that the key direction is approved.
- For a normal GDD, confirm at least the working title or title policy, core premise, target mode/platform, and core loop or signature mechanic.
- If the user asks for a document before those choices are settled, write a short design brief or questions list instead of a full GDD, or clearly mark the GDD as a draft with an `Unconfirmed Assumptions` section.

## Thinking Modes

Use these modes flexibly, not as a strict stage machine.

| Mode | Use When | Output |
|---|---|---|
| Clarify | The idea is vague or intent/constraints are missing. | A concise interpretation plus one or two targeted questions. |
| Brainstorm | The user wants ideas or the design space is too narrow. | 3-5 concrete directions, each with a gameplay or story hook. |
| Refine | Multiple options need comparison or commitment. | Pros, cons, complexity, risks, recommendation, and validation path. |
| Document | Decisions are stable enough to preserve or the user requested a draft. | Section-scoped doc updates and project-context updates, with assumptions clearly labeled when unapproved. |

## Project Context

Codex session memory is useful but not enough for Arcane Forge work. Persist durable project context locally so future Codex sessions, Arcane Forge Studio, or web users can continue.

Machine store:

```text
.arcane-forge/project-context.json
```

Human mirror:

```text
docs/design_memory.md
```

Keep these fields:

- `established_facts`: confirmed facts about genre, audience, scope, controls, platform, mechanics, story, art, audio, or constraints.
- `design_decisions`: user-approved decisions and their rationale when known.
- `agent_decisions`: locally retained agent-selected working decisions under explicit delegation; not human-approved and not automatically pushed into confirmed service context.
- `user_preferences`: durable preferences about taste, workflow, visuals, difficulty, scope, or review style.
- `open_questions`: unresolved design questions with priority.
- `rejected_ideas`: explicitly rejected ideas, options, or findings.
- `active_document_path`: the intended target doc when the user or workspace establishes one.

Update project context local-first. Merge records instead of overwriting wholesale unless the user explicitly asks for a reset. Dedupe near-identical questions and records. Close an open question when a new fact or decision answers it. Keep high-priority open questions when compressing.

Use the portable CLI when possible:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game context status
python3 scripts/arcane_forge.py --workspace /path/to/game context import --input context.json
python3 scripts/arcane_forge.py --workspace /path/to/game context export
python3 scripts/arcane_forge.py --workspace /path/to/game context status --project-id 123 --remote
python3 scripts/arcane_forge.py --workspace /path/to/game context pull --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context push --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context diff --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context apply-plan --project-id 123 --input reconcile-plan.json
```

Remote project-context sync uses existing GDA v2 service routes:

```text
GET /api/v2/design-agent/projects/{project_id}/project-context
POST /api/v2/design-agent/projects/{project_id}/project-context
PATCH /api/v2/design-agent/projects/{project_id}/project-context/{entry_id}
DELETE /api/v2/design-agent/projects/{project_id}/project-context/{entry_id}
```

The service accepts project-context types `preference`, `decision`, `rejection`, and `domain_concept`. Map local facts to `domain_concept`, decisions to `decision`, preferences to `preference`, and rejected ideas to `rejection`. Keep `open_questions` local-only unless the service adds a project-level question type.

Project-context sync should be semantic, not append-only. Use `context diff` to compare local memory with remote project context, then have Codex write an explicit reconcile plan with `create`, `update`, `delete`, and `keep` decisions. Apply that plan with `context apply-plan`; pass `--allow-delete` only after explicit delete review.

Codex session context is maintained by Codex. Do not mirror normal Codex session state into Studio session-context APIs. Use session-context commands only when explicitly continuing or importing an old Studio GDA session.

## Design Docs

Keep design docs under `docs/`. Preserve user edits. For repeated section updates, prefer section markers:

```markdown
<!-- section_id: core_loop -->

## Core Loop

...
```

When editing a section, update only the matching section and preserve unrelated sections. If no documents exist, create the first doc when the user asks to write or document something. If multiple docs exist and no active target is clear, ask one concise target-selection question.

Canonical docs should separate:

- Confirmed facts and approved decisions.
- Proposed options.
- Unconfirmed assumptions.
- Open questions.

Do not bury unapproved agent choices inside polished prose where they look final.

Use the portable CLI for service-backed docs when auth and project config exist:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game docs status --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game docs pull --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game docs push --project-id 123
```

Sync metadata lives in:

```text
.arcane-forge/sync-manifest.json
```

Pull before major design-document edits. Push after human-approved milestones or explicit delegated working-design milestones; keep authorship/review labels in the documents. If local and remote both changed since the last sync, stop and report a conflict instead of overwriting. Syncing a working document does not confirm its agent-selected choices in service project context.

## Gap Resolution

Use this when the user asks how to improve a design gap or decide between unknowns.

1. Inspect docs, source, current feature status, and available KB/reference material.
2. State the gap, severity, and why it matters to player experience.
3. Present 2-3 approaches with pros, cons, implementation complexity, and expected impact.
4. Recommend one approach with rationale grounded in constraints.
5. Define immediate next steps, validation checks, and up to three open questions.
6. Persist any accepted decision into project context and docs.

## Delta-GDD Mutation

Use this when creating a game mutation or variant.

1. Inspect the source game docs, code, feedback summaries, and current playable state.
2. Identify which mutation briefs or improvement goals are covered.
3. Draft `docs/delta_pitch.md` first. Get explicit approval interactively; under end-to-end delegation, record why the agent selected it.
4. Draft `docs/delta_gdd.md` after human approval or the documented delegated selection.
5. Include new features, modified features with before-to-after notes, removed/deprecated items, balance diffs, art/audio requests, and up to five open questions.
6. Interactive work waits for both approvals before assets or code. Delegated work proceeds after both working documents are complete and marked pending human review, with a build plan saved first.

## Response Pattern

After a local or remote operation:

1. Check the result or file state.
2. Say what actually changed.
3. Mention conflicts or skipped items plainly.
4. Offer one concrete next action when useful.

Avoid saying "I saved this" or "I synced this" unless the file write or API call actually completed.
