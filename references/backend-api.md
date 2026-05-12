# Arcane Forge Backend API Reference

Default base URL:

```text
https://arcane-forge-service.dev.arcaneforge.ai/
```

The CLI appends `/api/v1` for Arcane Forge API calls.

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

The CLI defaults to three image generation requests per image asset because image quality is variable. Use `--count 1` only when intentionally conserving quota or doing a connectivity smoke test.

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
