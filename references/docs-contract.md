# Arcane Forge Docs Contract

Every game workspace should keep design and build state under `docs/`.

## Required Files

- `docs/gdd.md`: core game design, gameplay loop, controls, systems, progression, and acceptance criteria.
- `docs/delta_pitch.md`: human-approved or explicitly delegated working mutation pitch. Required before mutation builds.
- `docs/delta_gdd.md`: human-approved or explicitly delegated working mutation GDD. Required before mutation builds.
- `docs/reverse_gdd.md`: reference-video analysis when requested; evidence, not the new game's approved design.
- `docs/art_design.md`: art direction, camera/framing, asset list, sizes, style constraints, and prompt notes.
- `docs/audio_design.md`: SFX list, music list, timing, mood, loop requirements, and implementation notes.
- `docs/implementation_plan.md`: long-lived implementation strategy and architecture notes.
- `docs/build_plan/<plan_title>.md`: historical build or iteration plan. Required before code edits or asset generation.
- `docs/feature_status.md`: implemented, in-progress, blocked, waiting-for-test, and deferred items.
- `docs/asset_manifest.json`: structured asset state.
- `docs/design_memory.md`: human-readable mirror of durable project context from `.arcane-forge/project-context.json`. Create or update when facts, decisions, preferences, open questions, rejected ideas, or active document targets change.
- `docs/test_preferences.md`: repo-local playtest calibration, subjective visual/game-feel preferences, and accepted design intent. Create after the first user feedback on a playtest report.
- `docs/playtest_feedback.json`: optional structured feedback history keyed by report finding IDs. Create when structured feedback would help future automated playtests.

## Project Context

Persist durable design context in the workspace:

- Machine store: `.arcane-forge/project-context.json`
- Human mirror: `docs/design_memory.md`

The machine store should include:

- `established_facts`: confirmed facts about the game and constraints.
- `design_decisions`: user-approved decisions and rationale when known.
- `agent_decisions`: agent-selected working decisions under explicit delegation; local-only pending human review.
- `user_preferences`: durable preferences about taste, workflow, scope, or review style.
- `open_questions`: unresolved questions with priority.
- `rejected_ideas`: ideas, options, or findings the user rejected.
- `active_document_path`: the current intended document target when known.

Merge project-context updates local-first. Do not overwrite the whole store unless the user asks for a reset. Dedupe equivalent records, close open questions when a fact or decision answers them, and keep high-priority questions during compression.

When syncing local project context to Arcane Forge service, map local buckets to service project-context types:

- `established_facts` -> `domain_concept`
- `design_decisions` -> `decision`
- `user_preferences` -> `preference`
- `rejected_ideas` -> `rejection`
- `open_questions` -> durable local docs only until the project-context service supports a question type
- `agent_decisions` -> local-only; never automatically converted to confirmed service decisions

## Authorship And Review Status

Every newly generated design document must identify its source/author, execution authority (`interactive` or `delegated`), and human-review status. A delegated GDD may be the implementation basis while marked `pending_human_review`; do not write "approved" merely because the agent chose it. Keep user-confirmed constraints separate from agent choices. A synced working document retains these labels; uploading it does not confirm its contents in project context.

Use `agent_decisions` records such as `{"decision": "Use a rotating gravity field", "source_run_id": "run-id", "source": "agent_delegated"}`. Keep agent-rejected options in the run/design rationale rather than claiming the human rejected them. Only explicit human feedback can promote a choice into `design_decisions`; preserve the decision's provenance and reconcile its pending record without dropping unrelated context.

## Reverse GDD And Original Directions

Include source/provenance, source duration, provider/model and prompt/schema versions, time-coded `observed_in_video`, `likely_inferred`, and `speculative_extension` sections, and uncertainties. Cover loop, controls, state, entities, progression, failure/reward conditions, and feedback using evidence references. A summary of an inference must remain labeled inferred. Absence from a short clip does not prove a rule does not exist.

Offer a few original mechanical/visual directions after analysis. Unless the user delegated or requested more, wait for selection before full new-game design or code. Do not treat a reverse GDD as an approved GDD or require implementation of a reference clone.

## Portable Artifacts

Write into the user-selected workspace, never an assumed personal directory. Pair generated Markdown documents with dark HTML using the skill's `scripts/render_docs.py` internal helper, including design memory and reports. Keep credentials, provider request bodies, base64 media, and private auth files out of docs and sync. Resume information belongs in `.arcane-forge/run.json`; record the user brief/authority, selected workspace, active work, artifact pointers, known generation IDs, and blockers without credentials.

## Section Markers

For docs that will be updated repeatedly, prefer section markers before level-two headings:

```markdown
<!-- section_id: core_loop -->

## Core Loop

...
```

When updating a section, preserve unrelated sections and user edits. If no docs exist, create the first relevant `.md` file when the user asks to document something. If multiple docs exist and the target is ambiguous, ask one concise target-selection question.

## Sync Contract

Use `.arcane-forge/sync-manifest.json` to track local and remote document state:

- `file_path`
- `document_name`
- `remote_file_id`
- `remote_created_at`
- `remote_authority_level`
- `local_hash`
- `last_pulled_hash`
- `last_uploaded_hash`
- `last_downloaded_at`
- `last_uploaded_at`

Docs sync uses the Arcane Forge Knowledge Base file API, not the GDA v2 design-document/version API:

- `GET /api/v1/projects/{project_id}/files`
- `GET /api/v1/projects/{project_id}/files/{file_id}/download`
- `POST /api/v1/projects/{project_id}/files`

The upload endpoint is shared by new local docs and changed existing docs. Send multipart/form-data with `file` containing local bytes named with the local basename, plus `filename` containing the Arcane Forge document name, normally the workspace-relative docs path. The backend creates the new active KB entry/version and deprecates older entries.

Pull remote docs before major design edits when auth and project config are available. Pull resolves active document entries by `document_name`, skips non-document entries, downloads through signed URLs, and skips entries that are not storage-backed or not completed. Push human-approved or labeled delegated working docs after milestones. If the tracked remote file changed, stop and report a conflict instead of overwriting.

Remote project-context sync uses existing GDA v2 service routes:

- `GET /api/v2/design-agent/projects/{project_id}/project-context`
- `POST /api/v2/design-agent/projects/{project_id}/project-context`
- `PATCH /api/v2/design-agent/projects/{project_id}/project-context/{entry_id}`
- `DELETE /api/v2/design-agent/projects/{project_id}/project-context/{entry_id}`

The sync manifest should record context metadata under `context`, including local hash, remote hash, remote entry ids, `project_memory_version`, last pulled hash/time, and last uploaded hash/time. Do not silently delete remote project-context entries during local push. Create missing confirmed entries, skip exact duplicates, and report unsupported local buckets.

Project-context reconciliation should be semantic, not append-only. When local memory and remote project context disagree, inspect the evidence and produce an explicit reconcile plan:

- `create`: add a missing durable fact, decision, preference, or rejection.
- `update`: replace an obsolete or weaker remote entry with clearer current wording.
- `delete`: remove a remote entry that is wrong, superseded, or no longer accepted.
- `keep`: leave equivalent or still-useful entries unchanged.

Apply remote deletes only after explicit review or approval. The CLI enforces this with `context apply-plan --allow-delete`. After applying the plan, refresh `.arcane-forge/project-context.json` and `docs/design_memory.md` so local memory reflects the service-visible project context plus durable local-only open questions.

Codex session context is maintained by Codex. Do not mirror normal Codex session state into Arcane Forge Studio session-context APIs by default.

Studio session context panel state is separate from project context:

- `GET /api/v2/design-agent/sessions/{session_id}/context`
- `PATCH /api/v2/design-agent/sessions/{session_id}/context`

Use these session routes only when explicitly continuing or importing an old Studio GDA session. Durable open questions for Codex-led work should remain in `.arcane-forge/project-context.json` and `docs/design_memory.md`; promote only accepted durable facts, decisions, preferences, and rejections into service project context.

## Asset Manifest Shape

Use a top-level object with `version` and `assets`.

```json
{
  "version": 1,
  "assets": [
    {
      "id": "player_ship",
      "kind": "image",
      "name": "Player Ship",
      "description": "Readable player avatar for portrait play.",
      "prompt": "Sleek readable player ship, transparent background...",
      "tags": ["player", "sprite"],
      "backend_asset_id": null,
      "backend_generation_id": null,
      "status": "planned",
      "local_path": null,
      "integration_status": "not_started",
      "requirements": {
        "size": "512x512",
        "aspect_ratio": "1:1",
        "remove_background": true
      },
      "notes": ""
    }
  ]
}
```

## Status Values

Asset `status`:

- `planned`
- `created`
- `generating`
- `completed`
- `failed`
- `abandoned`

Asset `integration_status`:

- `not_started`
- `downloaded`
- `integrated`
- `needs_review`
- `replaced`

## Build Plan Rules

Create `docs/build_plan/` when needed and write a new plan file before build-mode asset generation or code edits. Name each plan with a concise kebab-case title, for example `docs/build_plan/add-boss-wave.md` or `docs/build_plan/reskin-neon-noir.md`. Keep each plan concrete enough that another agent could continue the work without guessing.

Minimum sections:

- Goal
- Current State
- Code Tasks
- Asset Tasks
- Integration Order
- Verification
- Risks

For web builds, the Verification section must name the automated browser playtest flow, deterministic checks, visual/VLM screenshot review checkpoints, progression depth targets, planned video capture method, video artifact path or explicit skip criteria, the expected `test_result/<timestamp>_<iteration-name>/` artifact directory, and the criteria used to decide the game is playable and complete. If the test needs a runtime bridge or dev-only controls, describe the bridge contract and how assisted events will be labeled.

## Playtest Calibration Docs

Use `docs/test_preferences.md` to preserve user feedback that should affect future subjective visual, feel, balance, or polish judgments. Keep it short and written in the user's language when useful.

Suggested sections:

- Accepted Design Intent
- Rejected Findings
- Visual And Readability Preferences
- Balance And Game-Feel Preferences
- Open Questions

Use `docs/playtest_feedback.json` when structured history is useful:

```json
{
  "version": 1,
  "feedback": [
    {
      "report_dir": "test_result/20260529-120000_automated-playtest",
      "finding_id": "V-002",
      "decision": "rejected",
      "summary": "Dense enemy crowding is intentional pressure and should not be flagged by itself.",
      "applies_to": ["visual_density", "enemy_crowding"],
      "created_at": "2026-05-29T12:00:00+08:00"
    }
  ]
}
```

Do not use these docs to suppress deterministic blockers. Preferences can calibrate subjective warnings; objective failures still need evidence and reporting.

## Mutation Docs

Use mutation docs when creating a variation of an existing game.

`docs/delta_pitch.md` minimum sections:

- Source Game
- Shared Concepts
- Proposed Changes
- New Player Experience
- Scope
- Acceptance Criteria
- Approval Status

`docs/delta_gdd.md` minimum sections:

- Selected Pitch Summary (identify human approval or delegated agent selection)
- Inherited Systems
- Changed Systems
- Controls
- Content And Progression
- Art Delta
- Audio Delta
- Technical Delta
- Acceptance Criteria
- Approval Status

Interactive mutation work requires user approval of both documents before assets/code. Explicit end-to-end delegation permits execution after both working documents are complete, labeled pending human review, and a build plan is saved. Delegation does not fabricate approval or remove the final human playtest gate.

## Gap Resolution Docs

When documenting a design gap or decision analysis, include:

- Gap Analysis
- Current State
- Evidence Reviewed
- Recommended Approaches
- Recommended Decision
- Validation Plan
- Open Questions

Store accepted decisions in both the target design doc and project context.

## Existing Docs

If a workspace already uses differently named docs, preserve them and add the required normalized files only when needed. Link or summarize older docs instead of deleting them.
