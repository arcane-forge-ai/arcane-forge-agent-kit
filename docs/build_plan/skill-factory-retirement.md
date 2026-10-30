# Skill Update and Factory Retirement

Historical implementation record (August 2026): implementation and factory retirement completed with 69 offline checks. Live Doubao verification was blocked by connectivity; the game pilot still needed a destination and AF credential source. Its report and recovery archives remain local under the ignored `test_result/20260831-020604_skill-factory-retirement/` directory. This record is not a current live-service verification claim. Use the repository README for current installation.

## Goal

Make the existing Arcane Forge game-agent conversational, portable, and capable of explicitly delegated research-to-playable work. Retire the standalone factory after moving only reusable native-video and document helpers into the packaged skill.

## Current State

The kit has unrelated local upload/comment work that must be preserved. Its baseline is 31 passing unit tests. Factory source has no Git history; a credential-free recovery archive was created before edits. Historical reports, run data, the private env file, and the rest of the user-created virtual environment are retained.

## Tasks

- Add independent Doubao media/schema/request/artifact helpers, safe configuration checks, and Markdown/HTML rendering.
- Keep conversational approvals; let an explicit end-to-end brief authorize agent-selected designs without claiming human approval.
- Preserve local agent decisions separately from confirmed context and exclude them from automatic remote confirmation.
- Update skill, portable instructions, mirrors, and behavioral tests without changing backend APIs.
- Validate in an isolated environment, run a live video check, and execute a new pilot only in a user-selected destination.
- Archive then remove redundant factory source, tests, packaging, and its installed entrypoint.

## Verification

Record results under `test_result/20260831-020604_skill-factory-retirement/`. Distinguish baseline/unit/mocked tests, live Doubao semantic verification, independent skill behavior review, and a full game pilot. The pilot requires one portrait Chrome target, natural and assisted coverage labels, screenshots, gameplay recording or an exact failure reason, and an honest human-playtest handoff.

## Boundaries

No scheduler, spending-cap machinery, backend changes, commits, pushes, or publication. Credentials are consumed by helpers, never pasted into chat or shipped. No fallback video model. Missing live prerequisites remain explicit blockers rather than fabricated completion.
