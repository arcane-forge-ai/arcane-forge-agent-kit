# Arcane Forge Backend API Reference

Default base URL:

```text
https://arcane-forge-service.dev.arcaneforge.ai/
```

The CLI appends `/api/v1` for asset, project, and Knowledge Base file calls. It appends `/api/v2/design-agent` only for GDA v2 project-context and session-context calls.

## Auth

Preferred auth is Supabase email/password login. The CLI calls:

- `POST {SUPABASE_URL}/auth/v1/token?grant_type=password`
- `POST {SUPABASE_URL}/auth/v1/token?grant_type=refresh_token`

Headers:

- `apikey: {SUPABASE_ANON_KEY}`
- `Content-Type: application/json`

Arcane Forge API headers:

- Supabase/manual token: `Authorization: Bearer <token>`
- Dev fallback: `X-User-ID: <uuid>` when backend supports `ALLOW_DEV_AUTH=true`

## Projects

- `GET /api/v1/projects`
- `POST /api/v1/projects`

Create body:

```json
{
  "name": "Game Name",
  "description": "Short description"
}
```

## Knowledge Base Document Files

Base path:

```text
/api/v1
```

Workspace doc sync uses the same Knowledge Base file endpoints as the VS Code extension and Studio service:

- `GET /projects/{project_id}/files`
- `GET /projects/{project_id}/files/{file_id}/download`
- `POST /projects/{project_id}/files`

List responses are filtered locally to `entry_type == "document"`. The active remote document for each `document_name` is the newest non-deprecated file entry, ordered by `created_at` then `id`. Remote entries are considered ready only when they have storage and `status` is empty or `completed`.

Pull uses the signed download URL flow:

1. `GET /projects/{project_id}/files`
2. Resolve active ready document entries.
3. `GET /projects/{project_id}/files/{file_id}/download`
4. Raw `GET` on the returned signed `download_url`.

Push uses one multipart upload endpoint for both new local docs and changed existing docs:

```text
POST /projects/{project_id}/files
Content-Type: multipart/form-data
```

Multipart fields:

- `file`: local file bytes, with multipart filename set to `path.basename(localFilePath)`.
- `filename`: Arcane Forge document name, normally the workspace-relative docs path such as `gdd.md` or `systems/economy.md`.

There is no in-place content update call in this sync flow. Uploading a changed existing document relies on backend Knowledge Base behavior: create a new active KB file entry/version and deprecate the old one. The CLI relists files after upload and records the new active `remote_file_id`.

Manifest document entries use file-id tracking:

```json
{
  "file_path": "gdd.md",
  "document_name": "gdd.md",
  "remote_file_id": 123,
  "remote_created_at": "2026-07-07T00:00:00Z",
  "remote_authority_level": "reference",
  "local_hash": "sha256...",
  "last_pulled_hash": "sha256...",
  "last_uploaded_hash": "sha256...",
  "last_downloaded_at": "2026-07-07T00:00:00Z",
  "last_uploaded_at": "2026-07-07T00:00:00Z"
}
```

Before pushing a changed local document, the CLI compares the tracked `remote_file_id` against the current active remote entry for the same `document_name`. If the active remote id changed, it reports a conflict unless `--force` is supplied.

## GDA v2 Project Context And Session Extraction

Project context is stored by the service-backed GDA v2 project memory and exposed through:

- `GET /projects/{project_id}/project-context`
- `POST /projects/{project_id}/project-context`
- `PATCH /projects/{project_id}/project-context/{entry_id}`
- `DELETE /projects/{project_id}/project-context/{entry_id}`
- `POST /sessions/{session_id}/knowledge/extract`

List query parameters:

- `limit`: 1-200, default 50 in the service.
- `cursor`: page cursor from `next_cursor`.
- `type`: optional filter, one of `preference`, `decision`, `rejection`, `domain_concept`.
- `q`: optional text query.

List response:

```json
{
  "items": [
    {
      "id": "mem_...",
      "type": "decision",
      "content": "Use local two-player first.",
      "status": "confirmed",
      "source_session_id": "manual",
      "source_history_index": 0,
      "original_text": null,
      "created_at": "2026-06-27T00:00:00Z",
      "superseded_by": null
    }
  ],
  "next_cursor": null,
  "project_memory_version": 4
}
```

Create body:

```json
{
  "type": "decision",
  "content": "Use local two-player first.",
  "original_text": "Optional source quote"
}
```

Update body:

```json
{
  "content": "Updated context text",
  "type": "decision",
  "version": 4
}
```

The service accepts only `preference`, `decision`, `rejection`, and `domain_concept`. Local `open_questions` remain local-only unless the service adds a question type. Session extraction creates pending knowledge from a session; it does not automatically mean every extracted item is confirmed project context.

Project-context reconciliation commands:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game context diff --project-id 123
python3 scripts/arcane_forge.py --workspace /path/to/game context apply-plan --project-id 123 --input reconcile-plan.json
```

Reconcile plan shape:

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

`apply-plan` requires `--allow-delete` when the plan contains deletes. Treat the plan as agent-authored semantic reconciliation: inspect local docs/context and remote project-context entries first, then decide whether each item is an add, update, delete, or keep. The CLI applies the reviewed operations and refreshes `.arcane-forge/project-context.json` plus `docs/design_memory.md`.

## Optional GDA v2 Session Context Panel

Codex session context is maintained by Codex during Codex-led work. Do not mirror ordinary Codex session state into Arcane Forge Studio session-context APIs. The routes below are only for explicitly continuing, inspecting, or importing an old Studio GDA session.

Session context is per-session and drives the Arcane Forge Studio context panel:

- `GET /sessions/{session_id}/context`
- `PATCH /sessions/{session_id}/context`

Read response fields:

- `established_facts`
- `open_questions`
- `design_decisions`
- `user_preferences`
- `stages`
- `current_focus`

Patch body:

```json
{
  "key": "open_questions_remove",
  "value": {"question": "Should bribe gold transfer to the opponent?"}
}
```

Optional CLI commands:

```bash
python3 scripts/arcane_forge.py --workspace /path/to/game context session-get --session-id SESSION_ID
python3 scripts/arcane_forge.py --workspace /path/to/game context session-pull --session-id SESSION_ID --project-id 123
```

Use project context for durable memory that should be visible across Arcane Forge Studio/web/service continuation. Keep Codex-led open questions in local project memory and `docs/design_memory.md` until the service adds project-level question support.

## Image Assets

- `GET /api/v1/{project_id}/assets`
- `POST /api/v1/{project_id}/assets`
- `POST /api/v1/{project_id}/assets/batch-create`
- `POST /api/v1/assets/{asset_id}/generations`
- `GET /api/v1/generations/{generation_id}`
- `POST /api/v1/generations/{generation_id}/favorite`
- `POST /api/v1/{project_id}/assets/generate-prompt`
- `POST /api/v1/{project_id}/assets/extract`

Asset body:

```json
{
  "name": "Player Ship",
  "description": "Readable player avatar",
  "tags": ["player", "sprite"],
  "metadata": {}
}
```

Generation body:

```json
{
  "prompt": "Image prompt",
  "model": "gpt-image-1",
  "generation_config": {
    "remove_background": true,
    "aspect_ratio": "1:1",
    "quality": "medium"
  }
}
```

The CLI defaults to three image generation requests per image asset because image quality is variable. During delegated work, submit those three candidates individually with `--count 1`, recording each returned generation ID before the next request so interruption cannot lose earlier submissions. One candidate total is appropriate only when explicitly conserving quota or doing a connectivity smoke test.

### External Image Registration And Upload

- `POST /api/v1/assets/{asset_id}/generations/external`
- `POST /api/v1/generations/{generation_id}/upload`

Registration requires asset-project membership and returns a pending normal image generation. It accepts optional prompt, provider, model, generation configuration, source timestamp, and metadata. `origin` is `external_generated`, `user_authored`, or `historical_import`.

Upload keeps the existing multipart `file` field but now requires generation-project membership. The service decodes PNG, JPEG, or WebP content up to the configured 50 MiB default, records SHA-256 and upload provenance, and supports retry with the same pending or failed generation ID. Completed-generation replacement remains compatible.

Public Supabase image URLs, `GET /api/v1/files/images/{image_id}`, and `GET /api/v1/assets/{asset_id}/thumbnail` remain public. Do not infer that image metadata or upload mutation is public.

Single-upload commands:

```bash
python3 scripts/arcane_forge.py image upload --project-id 50 --name "Sunlit King" --file assets/sunlit-king.png --prompt-file prompts/sunlit-king.md
python3 scripts/arcane_forge.py image upload --asset-id ASSET_ID --file assets/variant.webp --origin user_authored
python3 scripts/arcane_forge.py image upload --generation-id GENERATION_ID --file assets/retry.png
```

`image upload-manifest` accepts a version-1 manifest grouping image entries under logical assets. `--dry-run` makes only member-protected read requests. Execution writes a new append-only JSONL ledger, and `--resume-from` rejects changed manifests or file hashes, skips completed entries, and reuses a recorded generation ID for failed uploads.

Agents must preserve any external generation prompt in a local prompt file or the import manifest. Inline single-upload prompts are copied to `.arcane-forge/prompts/`.

## Resource Comments

- `GET /api/v1/projects/{project_id}/comments`
- `POST /api/v1/projects/{project_id}/comments`
- `PATCH /api/v1/projects/{project_id}/comments/{comment_id}`
- `DELETE /api/v1/projects/{project_id}/comments/{comment_id}`

Resource types are `project`, `image_asset`, `image_generation`, `sfx_asset`, `sfx_generation`, `music_asset`, and `music_generation`. Project comments have no resource ID; all other comments require a target in the requested project.

Comments are flat chronological Markdown discussions. Members read and create, authors edit or soft-delete their own comments, and owners can soft-delete any comment without editing another author's body. Deleted responses retain attribution and timestamps with `body: null`.

```bash
python3 scripts/arcane_forge.py comments list --project-id 50 --resource-type project
python3 scripts/arcane_forge.py comments add --project-id 50 --resource-type image_generation --resource-id GENERATION_ID --body-file review.md
python3 scripts/arcane_forge.py comments edit --project-id 50 --comment-id 123 --body "Updated review"
python3 scripts/arcane_forge.py comments delete --project-id 50 --comment-id 123
```

Treat comments as discussion, not approved design truth. Promotion into project context or canonical docs requires explicit human confirmation.

## SFX Assets

- `GET /api/v1/{project_id}/sfx-assets`
- `POST /api/v1/{project_id}/sfx-assets`
- `POST /api/v1/{project_id}/sfx-assets/batch-create`
- `POST /api/v1/sfx-assets/{asset_id}/generations`
- `GET /api/v1/sfx-generations/{generation_id}`
- `PUT /api/v1/sfx-assets/{asset_id}/favorite/{generation_id}`
- `POST /api/v1/{project_id}/sfx-assets/generate-prompt`
- `POST /api/v1/{project_id}/sfx-assets/extract`

Generation body:

```json
{
  "prompt": "Short sound effect description",
  "negative_prompt": "avoid music",
  "model": "elevenlabs",
  "duration_seconds": 1.5,
  "prompt_influence": 0.7
}
```

## Music Assets

- `GET /api/v1/{project_id}/music-assets`
- `POST /api/v1/{project_id}/music-assets`
- `POST /api/v1/music-assets/{asset_id}/generations`
- `GET /api/v1/music-generations/{generation_id}`
- `PUT /api/v1/music-assets/{asset_id}/favorite/{generation_id}`
- `POST /api/v1/{project_id}/music-assets/generate-prompt`

Generation body:

```json
{
  "prompt": "Music direction",
  "music_length_ms": 60000
}
```

## Generation States

Poll until `status` is one of:

- Success: `completed`
- Failure: `failed`, `cancelled`
- Still running: `pending`, `queued`, `generating`

Download from `image_url` or `audio_url` when present.
