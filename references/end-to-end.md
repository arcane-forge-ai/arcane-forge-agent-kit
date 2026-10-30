# Explicitly Delegated Research-to-Playable Work

## Authority, Not A Second Workflow Engine

Use this reference only when the user asks the agent to choose a direction and connect design, assets, implementation, and testing through a playable result. It changes where human design approval is requested; it does not authorize unrelated work. A weekly scheduler can later send such a prompt, but this skill neither creates schedules nor assumes every unattended prompt grants delegation.

Keep ordinary research/video/design requests at their requested endpoint. Under delegation, creative choices can be made without intermediate approval turns, but remain agent-selected pending human review. Publishing, destructive conflict resolution, provider substitution, credential disclosure, and scope expansion still need separate authorization. There are no per-run spending caps in this version; existing service quotas still apply.

## Setup And Durable Progress

Resolve the exact workspace or parent directory the user selected before creating project files. If absent or ambiguous, ask; unattended work returns `needs_configuration`. Do not infer a destination from a developer machine layout. Confirm permissions and existing contents without overwriting another game. For a new folder, create it without replacement; for existing work, inspect and preserve its state.

Read the relevant setup and evidence instructions in `research-and-video.md`. Check required credentials and dependencies without printing secrets. The user configures credentials through a local file/editor or existing environment; the agent operates commands. No Doubao key is needed if the brief genuinely requires no video analysis.

Maintain a lightweight `.arcane-forge/run.json` journal with a unique run ID, the user's brief and explicit delegation, selected workspace, requested endpoint, current work/checkpoints, artifact pointers, generation IDs, and any blockers. This is agent-owned progress, not a fixed candidate state machine. Keep secrets out. On resume, read the journal, docs, actual source, and generation status before taking action.

## Connected Workflow

1. **Learn as needed.** Research public references or analyze a supplied clip. Record provenance and uncertainty. Do not force a 10/3/1 funnel, ranking formula, or video analysis for an original idea that does not need it.
2. **Choose an original direction.** Compare plausible directions, record why one is selected and why alternatives were not selected. Prefer meaningful mechanical and visual differences, not a copied game with different colors. Use a working title attributed to the agent.
3. **Document before building.** Write the GDD, art/audio direction, and build plan. For a reference mutation, keep the Delta Pitch and Delta GDD; select them under the recorded delegation instead of waiting for two approvals. A source-video reverse GDD remains evidence, not the new design. Do not implement a reference clone merely to start the mutation.
4. **Build a coherent slice.** Default to one polished portrait Phaser/TypeScript/Vite game unless the brief specifies otherwise. Create an AF project, use existing AF image/SFX/music services, generate/download/integrate assets, implement directly in the active agent, and keep manifests/docs current.
5. **Play, inspect, repair.** Use the existing browser-testing reference and harness. Test natural core-loop play and representative deeper states, inspect screenshots, record video, diagnose findings, fix them, and repeat while meaningful progress is possible. Do not stop after compilation, startup, a mocked test, or the first failed report.
6. **Hand off for human playtesting.** Deliver a runnable local game, launch instructions, evidence, known limitations, and stable feedback IDs. Mark `awaiting_human_playtest`, not human-approved or guaranteed fun.

## Decisions And Service Sync

Keep user-provided/confirmed constraints in the existing confirmed buckets. Save agent-selected decisions in local `agent_decisions`; these guide the implementation but are not automatically sent into confirmed remote project context. Keep agent-rejected alternatives in design/run rationale, not the user's `rejected_ideas`.

Working documents may be synced to AF after meaningful milestones when the connected build brief authorizes project/assets/docs integration. Include author/source, delegated authority, and pending-human-review status in each. Read existing remote state and stop on conflicts; delegation does not permit forcing an overwrite or deleting remote records. Project/resource comments remain discussion until the human explicitly confirms promotion.

## Assets And Interrupted Requests

Honor the requested supported asset model. AF image models are selected through the existing model interface; the current SFX/music backend uses its supported ElevenLabs route. Do not pretend an unsupported audio model was selected or silently switch providers. Preserve every generation prompt and known generation ID.

Generate three image candidates per asset by default, but submit individually with internal `--count 1` calls during delegated work so each returned generation ID can be journaled before the next call. This preserves the existing quality-selection default without losing earlier IDs if a later submission fails. Record submission intent before chargeable work, then the result. Poll recorded jobs; do not treat a slow generation as failure. An uncertain submission is a reconciliation blocker, not permission to retry blindly. Do not introduce code-generated audio or placeholders unless the user approved that fallback.

## Completion Contract

A complete slice has understandable controls, a functioning core loop, progression/escalation, appropriate failure/completion/retry flows, and integrated assets matching the design. It has no unresolved blocking playability or readability defects. Test one portrait Chrome viewport by default and keep all test artifacts in a timestamped `test_result/` directory.

Record natural versus assisted coverage honestly. Assisted checkpoints verify a state's rendering, not natural reachability or balance. Include runtime/visual findings, screenshots, gameplay recording or an exact failure reason, reproduction steps, and remaining polish concerns. Pair Markdown documents with dark HTML.

Save intermediate reports and continue repairs; human feedback is requested at final handoff or a genuine blocker. Stop honestly for missing permissions/credentials, provider incompatibility, conflicting authority, or an implementation problem with no safe productive path. Save partial work and exact resume instructions; never call a blocked pilot verified. Existing unreviewed games do not block a separately requested new game.

## Worked Example And Regression Scenarios

The Merge Factory-derived workflow illustrates source-video analysis, a reverse GDD, an original gravity/field mutation, documented implementation, and deeper browser playtesting. Treat it as an example of connected work, not a required source project, engine dependency, or clone-first process.

Verify these observable scenarios when changing this skill:

- "Analyze this clip" stops at evidence/options without code or asset generation.
- "Help me think through this idea" facilitates instead of inventing an approved design.
- "Choose an original direction and finish a playable game here" records delegation and proceeds through design/build/repair without intermediate approvals.
- Missing destination or key leads to local setup, never a guessed path or a key requested in chat.
- Resume polls known generation IDs and reuses completed video requests; uncertain submissions stop.
- A failed runtime/visual check causes a repair attempt, not an automatic success report.
- Sync keeps pending agent decisions out of confirmed context.
