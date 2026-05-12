# Arcane Forge Docs Contract

Every game workspace should keep design and build state under `docs/`.

## Required Files

- `docs/gdd.md`: core game design, gameplay loop, controls, systems, progression, and acceptance criteria.
- `docs/delta_pitch.md`: approved mutation pitch for game variants. Required before mutation builds.
- `docs/delta_gdd.md`: approved mutation GDD describing inherited and changed design. Required before mutation builds.
- `docs/art_design.md`: art direction, camera/framing, asset list, sizes, style constraints, and prompt notes.
- `docs/audio_design.md`: SFX list, music list, timing, mood, loop requirements, and implementation notes.
- `docs/implementation_plan.md`: long-lived implementation strategy and architecture notes.
- `docs/build_plan/<plan_title>.md`: historical build or iteration plan. Required before code edits or asset generation.
- `docs/feature_status.md`: implemented, in-progress, blocked, waiting-for-test, and deferred items.
- `docs/asset_manifest.json`: structured asset state.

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

For web builds, the Verification section must name the Playwright browser flow, scenes that need screenshots, expected recording support when available, the expected `test_result/<timestamp>_<iteration-name>/` artifact directory, and the criteria used to decide the game is playable and complete.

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

- Approved Pitch Summary
- Inherited Systems
- Changed Systems
- Controls
- Content And Progression
- Art Delta
- Audio Delta
- Technical Delta
- Acceptance Criteria
- Approval Status

Both mutation docs must be discussed with the user and marked approved before code edits, asset generation, or build-plan execution for the mutation.

## Existing Docs

If a workspace already uses differently named docs, preserve them and add the required normalized files only when needed. Link or summarize older docs instead of deleting them.
