#!/usr/bin/env python3
"""Portable Arcane Forge agent CLI.

Stdlib-only helper for agent workflows: config, auth, projects, image/SFX/music
assets, generation polling, downloads, prompt generation, and asset extraction.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import mimetypes
import os
import posixpath
import shlex
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_API_BASE_URL = "https://arcane-forge-service.dev.arcaneforge.ai/"
TERMINAL_SUCCESS = {"completed"}
TERMINAL_FAILURE = {"failed", "cancelled"}
RUNNING_STATES = {"pending", "queued", "generating"}
IMAGE_ORIGINS = {"external_generated", "user_authored", "historical_import"}
COMMENT_RESOURCE_TYPES = {
    "project",
    "image_asset",
    "image_generation",
    "sfx_asset",
    "sfx_generation",
    "music_asset",
    "music_generation",
}
DEFAULT_MAX_IMAGE_UPLOAD_BYTES = 50 * 1024 * 1024


class ArcaneForgeError(RuntimeError):
    pass


@dataclass
class Context:
    workspace: Path
    env: dict[str, str] = field(repr=False)
    auth_path: Path
    env_file: Path | None = None

    @property
    def api_base_url(self) -> str:
        return self.env.get("ARCANE_FORGE_API_BASE_URL", DEFAULT_API_BASE_URL).rstrip("/")

    @property
    def api_v1_url(self) -> str:
        return f"{self.api_base_url}/api/v1"

    @property
    def design_v2_url(self) -> str:
        return f"{self.api_base_url}/api/v2/design-agent"

    @property
    def project_id(self) -> str | None:
        value = self.env.get("ARCANE_FORGE_PROJECT_ID", "").strip()
        return value or None


def parse_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            result[key] = value
    return result


def load_context(args: argparse.Namespace) -> Context:
    workspace = Path(args.workspace or os.getcwd()).expanduser().resolve()
    config_dir = workspace / ".arcane-forge"
    default_env_path = config_dir / "agent.env"
    env_path = Path(args.env_file).expanduser().resolve() if args.env_file else default_env_path
    if args.env_file and not env_path.is_file():
        raise ArcaneForgeError("The selected env file does not exist or is not a readable file")
    env = dict(os.environ)
    try:
        env.update(parse_env_file(env_path))
    except (OSError, UnicodeError) as exc:
        raise ArcaneForgeError("The selected env file cannot be read") from exc
    return Context(workspace=workspace, env=env, auth_path=config_dir / "auth.json", env_file=env_path if args.env_file else None)


def ensure_config_dir(ctx: Context) -> Path:
    path = ctx.workspace / ".arcane-forge"
    if not path.resolve().is_relative_to(ctx.workspace.resolve()):
        raise ArcaneForgeError("Configuration directory escapes the selected workspace")
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json_arg(value: str | None, *, default: Any) -> Any:
    if not value:
        return default
    if value.startswith("@"):
        return json.loads(Path(value[1:]).read_text(encoding="utf-8"))
    return json.loads(value)


def print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def request_bytes(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: Any | None = None,
    timeout: int = 60,
) -> tuple[int, dict[str, str], bytes]:
    request_headers = dict(headers or {})
    data: bytes | None = None
    if body is not None:
        if isinstance(body, bytes):
            data = body
        else:
            data = json.dumps(body).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=request_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as exc:
        payload = exc.read().decode("utf-8", errors="replace")
        raise ArcaneForgeError(f"{method.upper()} {url} failed with {exc.code}: {payload}") from exc
    except urllib.error.URLError as exc:
        raise ArcaneForgeError(f"{method.upper()} {url} failed: {exc.reason}") from exc


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: Any | None = None,
    timeout: int = 60,
) -> Any:
    _, _, payload = request_bytes(method, url, headers=headers, body=body, timeout=timeout)
    if not payload:
        return None
    try:
        return json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ArcaneForgeError(f"Expected JSON from {url}, got: {payload[:200]!r}") from exc


def api_url(ctx: Context, path: str) -> str:
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{ctx.api_v1_url}/{path.lstrip('/')}"


def design_v2_url(ctx: Context, path: str) -> str:
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{ctx.design_v2_url}/{path.lstrip('/')}"


def load_auth(ctx: Context) -> dict[str, Any]:
    if not ctx.auth_path.exists():
        return {}
    return json.loads(ctx.auth_path.read_text(encoding="utf-8"))


def save_auth(ctx: Context, data: dict[str, Any]) -> None:
    ensure_config_dir(ctx)
    protect_workspace_credentials(ctx)
    if not ctx.auth_path.resolve().is_relative_to(ctx.workspace.resolve()):
        raise ArcaneForgeError("Auth-file path escapes the workspace")
    ctx.auth_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    try:
        ctx.auth_path.chmod(0o600)
    except OSError:
        pass


def supabase_url(ctx: Context, path: str) -> str:
    base = ctx.env.get("SUPABASE_URL", "").rstrip("/")
    if not base:
        raise ArcaneForgeError("SUPABASE_URL is required for Supabase auth")
    return f"{base}{path}"


def supabase_headers(ctx: Context) -> dict[str, str]:
    anon_key = ctx.env.get("SUPABASE_ANON_KEY", "")
    if not anon_key:
        raise ArcaneForgeError("SUPABASE_ANON_KEY is required for Supabase auth")
    return {"apikey": anon_key, "Content-Type": "application/json"}


def auth_headers(ctx: Context) -> dict[str, str]:
    mode = ctx.env.get("ARCANE_FORGE_AUTH_MODE", "supabase").strip() or "supabase"
    manual_token = ctx.env.get("ARCANE_FORGE_BEARER_TOKEN", "").strip()
    if manual_token:
        return {"Authorization": f"Bearer {manual_token}"}
    if mode == "manual-token":
        raise ArcaneForgeError("ARCANE_FORGE_BEARER_TOKEN is required for manual-token auth mode")
    if mode == "dev-header":
        user_id = ctx.env.get("ARCANE_FORGE_USER_ID", "").strip()
        if not user_id:
            raise ArcaneForgeError("ARCANE_FORGE_USER_ID is required for dev-header auth mode")
        return {"X-User-ID": user_id}
    if mode != "supabase":
        raise ArcaneForgeError(f"Unsupported ARCANE_FORGE_AUTH_MODE: {mode}")
    auth = load_auth(ctx)
    token = str(auth.get("access_token") or "")
    if not token:
        raise ArcaneForgeError("No Supabase access token found. Run auth login first.")
    return {"Authorization": f"Bearer {token}"}


def api_request(ctx: Context, method: str, path: str, body: Any | None = None) -> Any:
    return request_json(method, api_url(ctx, path), headers=auth_headers(ctx), body=body)


def api_request_v2(ctx: Context, method: str, path: str, body: Any | None = None) -> Any:
    return request_json(method, design_v2_url(ctx, path), headers=auth_headers(ctx), body=body)


def protect_workspace_credentials(ctx: Context) -> None:
    ignore = ctx.workspace / ".gitignore"
    if not ignore.resolve().is_relative_to(ctx.workspace.resolve()):
        raise ArcaneForgeError("Git-ignore path escapes the workspace")
    existing = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    additions = [line for line in (".arcane-forge/agent.env", ".arcane-forge/auth.json") if line not in existing.splitlines()]
    if additions:
        ignore.write_text(existing.rstrip("\n") + "\n" + "\n".join(additions) + "\n", encoding="utf-8")


def cmd_config_init(ctx: Context, args: argparse.Namespace) -> int:
    config_dir = ensure_config_dir(ctx)
    protect_workspace_credentials(ctx)
    example_path = config_dir / "agent.env.example"
    if not example_path.exists():
        example_path.write_text(
            "\n".join(
                [
                    "# Copy to .arcane-forge/agent.env or export equivalent shell variables.",
                    f"ARCANE_FORGE_API_BASE_URL={DEFAULT_API_BASE_URL}",
                    "ARCANE_FORGE_PROJECT_ID=",
                    "ARCANE_FORGE_AUTH_MODE=supabase",
                    "SUPABASE_URL=",
                    "SUPABASE_ANON_KEY=",
                    "SUPABASE_EMAIL=",
                    "# Prefer interactive prompt, SUPABASE_PASSWORD, or --password-stdin.",
                    "SUPABASE_PASSWORD=",
                    "# Dev fallback only when backend ALLOW_DEV_AUTH=true.",
                    "ARCANE_FORGE_USER_ID=",
                    "# Manual override, if needed.",
                    "ARCANE_FORGE_BEARER_TOKEN=",
                    "# Fill locally in an editor; never paste API keys into agent chat.",
                    "ARK_API_KEY=",
                    "# DOUBAO_API_KEY is also accepted; ARK_API_KEY wins within the same source.",
                    "DOUBAO_ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3",
                    "DOUBAO_VIDEO_MODEL=doubao-seed-2-0-pro-260215",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    result = {"workspace": str(ctx.workspace), "example": str(example_path)}
    if getattr(args, "credentials_file", False):
        target = config_dir / "agent.env"
        if not target.resolve().is_relative_to(ctx.workspace.resolve()):
            raise ArcaneForgeError("Credential-file path escapes the workspace")
        if not target.exists():
            # Do not copy a potentially user-edited example containing real credentials.
            target.write_text("# Fill in your key locally. Never paste it into chat.\nARK_API_KEY=\n", encoding="utf-8")
        if os.name == "posix":
            target.chmod(0o600)
        result["credentials_file"] = str(target)
        result["next_step"] = "Open this file in a local editor; do not print its contents"
    print_json(result)
    return 0


def skill_scripts_directory() -> Path:
    script_dir = Path(__file__).resolve().parent
    if not (script_dir / "video_analysis").is_dir():
        script_dir = script_dir.parent / "skills" / "arcane-forge-game-agent" / "scripts"
    return script_dir


def cmd_config_status(ctx: Context, _args: argparse.Namespace) -> int:
    script_dir = skill_scripts_directory()
    sys.path.insert(0, str(script_dir))
    from video_analysis.config import ConfigurationError, load_config
    try:
        status = load_config(ctx.workspace, ctx.env_file).public_status()
    except ConfigurationError as exc:
        raise ArcaneForgeError(str(exc)) from exc
    status["af_auth_configured"] = bool(ctx.env.get("ARCANE_FORGE_BEARER_TOKEN") or ctx.auth_path.is_file())
    print_json(status)
    return 0 if status["credential_configured"] else 2


def cmd_auth_login(ctx: Context, args: argparse.Namespace) -> int:
    email = args.email or ctx.env.get("SUPABASE_EMAIL")
    if not email:
        raise ArcaneForgeError("Provide --email or SUPABASE_EMAIL")
    if args.password_stdin:
        password = sys.stdin.read().rstrip("\n")
    else:
        password = ctx.env.get("SUPABASE_PASSWORD") or getpass.getpass("Supabase password: ")
    if not password:
        raise ArcaneForgeError("Password is required")
    data = request_json(
        "POST",
        supabase_url(ctx, "/auth/v1/token?grant_type=password"),
        headers=supabase_headers(ctx),
        body={"email": email, "password": password},
    )
    now = int(time.time())
    auth = {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "expires_at": now + int(data.get("expires_in") or 3600) - 60,
        "token_type": data.get("token_type", "bearer"),
        "user_id": (data.get("user") or {}).get("id"),
        "email": email,
    }
    save_auth(ctx, auth)
    print_json({"status": "logged_in", "auth_path": str(ctx.auth_path), "user_id": auth["user_id"]})
    return 0


def cmd_auth_refresh(ctx: Context, _args: argparse.Namespace) -> int:
    auth = load_auth(ctx)
    refresh_token = auth.get("refresh_token")
    if not refresh_token:
        raise ArcaneForgeError("No refresh token found. Run auth login first.")
    data = request_json(
        "POST",
        supabase_url(ctx, "/auth/v1/token?grant_type=refresh_token"),
        headers=supabase_headers(ctx),
        body={"refresh_token": refresh_token},
    )
    now = int(time.time())
    auth.update(
        {
            "access_token": data.get("access_token"),
            "refresh_token": data.get("refresh_token", refresh_token),
            "expires_at": now + int(data.get("expires_in") or 3600) - 60,
            "token_type": data.get("token_type", "bearer"),
            "user_id": (data.get("user") or {}).get("id", auth.get("user_id")),
        }
    )
    save_auth(ctx, auth)
    print_json({"status": "refreshed", "expires_at": auth.get("expires_at"), "user_id": auth.get("user_id")})
    return 0


def cmd_auth_status(ctx: Context, _args: argparse.Namespace) -> int:
    mode = ctx.env.get("ARCANE_FORGE_AUTH_MODE", "supabase")
    auth = load_auth(ctx)
    expires_at = auth.get("expires_at")
    print_json(
        {
            "mode": mode,
            "auth_path": str(ctx.auth_path),
            "has_access_token": bool(auth.get("access_token") or ctx.env.get("ARCANE_FORGE_BEARER_TOKEN")),
            "has_refresh_token": bool(auth.get("refresh_token")),
            "user_id": auth.get("user_id") or ctx.env.get("ARCANE_FORGE_USER_ID"),
            "expires_at": expires_at,
            "is_expired": bool(expires_at and int(expires_at) <= int(time.time())),
        }
    )
    return 0


def cmd_project_list(ctx: Context, _args: argparse.Namespace) -> int:
    print_json(api_request(ctx, "GET", "/projects"))
    return 0


def cmd_project_create(ctx: Context, args: argparse.Namespace) -> int:
    data = api_request(ctx, "POST", "/projects", {"name": args.name, "description": args.description})
    print_json(data)
    return 0


def cmd_project_ensure(ctx: Context, args: argparse.Namespace) -> int:
    projects = api_request(ctx, "GET", "/projects")
    for project in projects:
        if project.get("name") == args.name:
            print_json(project)
            return 0
    data = api_request(ctx, "POST", "/projects", {"name": args.name, "description": args.description})
    print_json(data)
    return 0


def require_project_id(ctx: Context, args: argparse.Namespace) -> str:
    project_id = getattr(args, "project_id", None) or ctx.project_id
    if not project_id:
        raise ArcaneForgeError("Provide --project-id or ARCANE_FORGE_PROJECT_ID")
    return str(project_id)


def tags_from_args(args: argparse.Namespace) -> list[str]:
    tags: list[str] = []
    for value in getattr(args, "tag", None) or []:
        tags.extend([item.strip() for item in value.split(",") if item.strip()])
    return tags


def kind_paths(kind: str) -> dict[str, str]:
    if kind == "image":
        return {
            "asset_collection": "assets",
            "asset_single": "assets",
            "generation_single": "generations",
            "favorite_method": "POST",
            "favorite": "generations/{generation_id}/favorite",
            "url_key": "image_url",
            "path_key": "image_path",
        }
    if kind == "sfx":
        return {
            "asset_collection": "sfx-assets",
            "asset_single": "sfx-assets",
            "generation_single": "sfx-generations",
            "favorite_method": "PUT",
            "favorite": "sfx-assets/{asset_id}/favorite/{generation_id}",
            "url_key": "audio_url",
            "path_key": "audio_path",
        }
    if kind == "music":
        return {
            "asset_collection": "music-assets",
            "asset_single": "music-assets",
            "generation_single": "music-generations",
            "favorite_method": "PUT",
            "favorite": "music-assets/{asset_id}/favorite/{generation_id}",
            "url_key": "audio_url",
            "path_key": "audio_path",
        }
    raise ArcaneForgeError(f"Unsupported kind: {kind}")


def cmd_asset_create(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    paths = kind_paths(kind)
    project_id = require_project_id(ctx, args)
    metadata = read_json_arg(args.metadata_json, default={})
    body = {"name": args.name, "description": args.description or "", "tags": tags_from_args(args), "metadata": metadata}
    print_json(api_request(ctx, "POST", f"/{project_id}/{paths['asset_collection']}", body))
    return 0


def cmd_asset_generate(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    paths = kind_paths(kind)
    if kind == "image":
        config = read_json_arg(args.config_json, default={})
        body = {"prompt": args.prompt, "model": args.model, "generation_config": config}
    elif kind == "sfx":
        body = {
            "prompt": args.prompt,
            "negative_prompt": args.negative_prompt,
            "model": args.model,
            "duration_seconds": args.duration_seconds,
            "prompt_influence": args.prompt_influence,
        }
        body = {key: value for key, value in body.items() if value is not None}
    else:
        body = {"prompt": args.prompt, "music_length_ms": args.music_length_ms}
    count = max(1, int(getattr(args, "count", 1)))
    generations = [
        api_request(ctx, "POST", f"/{paths['asset_single']}/{args.asset_id}/generations", body)
        for _ in range(count)
    ]
    if count == 1:
        print_json(generations[0])
    else:
        print_json({"asset_id": args.asset_id, "kind": kind, "count": count, "generations": generations})
    return 0


def fetch_generation(ctx: Context, kind: str, generation_id: str) -> dict[str, Any]:
    paths = kind_paths(kind)
    data = api_request(ctx, "GET", f"/{paths['generation_single']}/{generation_id}")
    if not isinstance(data, dict):
        raise ArcaneForgeError(f"Unexpected generation response for {generation_id}")
    return data


def cmd_asset_poll(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    deadline = time.time() + args.timeout
    last_data: dict[str, Any] = {}
    while True:
        last_data = fetch_generation(ctx, kind, args.generation_id)
        status = str(last_data.get("status") or "").lower()
        if status in TERMINAL_SUCCESS:
            print_json(last_data)
            return 0
        if status in TERMINAL_FAILURE:
            print_json(last_data)
            return 2
        if time.time() >= deadline:
            print_json({"status": "timeout", "last_generation": last_data})
            return 3
        if status and status not in RUNNING_STATES:
            print(f"Waiting on generation {args.generation_id}; status={status}", file=sys.stderr)
        time.sleep(args.interval)


def cmd_asset_favorite(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    paths = kind_paths(kind)
    if kind != "image" and not args.asset_id:
        raise ArcaneForgeError(f"{kind} favorite requires --asset-id")
    path = paths["favorite"].format(asset_id=args.asset_id, generation_id=args.generation_id)
    print_json(api_request(ctx, paths["favorite_method"], f"/{path}"))
    return 0


def extension_from_response(url: str, headers: dict[str, str], fallback: str) -> str:
    parsed_ext = Path(urllib.parse.urlparse(url).path).suffix
    if parsed_ext:
        return parsed_ext
    content_type = headers.get("Content-Type") or headers.get("content-type") or ""
    guessed = mimetypes.guess_extension(content_type.split(";")[0].strip())
    return guessed or fallback


def cmd_asset_download(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    paths = kind_paths(kind)
    generation = fetch_generation(ctx, kind, args.generation_id)
    url = generation.get(paths["url_key"])
    if not url:
        raise ArcaneForgeError(f"Generation {args.generation_id} has no downloadable URL")
    status, headers, payload = request_bytes("GET", str(url), timeout=args.timeout)
    del status
    fallback = ".png" if kind == "image" else ".mp3"
    if args.output:
        output = Path(args.output).expanduser()
        if not output.is_absolute():
            output = ctx.workspace / output
    else:
        ext = extension_from_response(str(url), headers, fallback)
        output = ctx.workspace / "assets" / "generated" / f"{kind}_{args.generation_id}{ext}"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(payload)
    result = {"generation_id": args.generation_id, "output": str(output), "bytes": len(payload)}
    if args.manifest_id:
        update_manifest_asset(
            ctx.workspace,
            args.manifest_id,
            {
                "backend_generation_id": args.generation_id,
                "local_path": str(output.relative_to(ctx.workspace)) if output.is_relative_to(ctx.workspace) else str(output),
                "status": "completed",
                "integration_status": "downloaded",
            },
        )
        result["manifest_id"] = args.manifest_id
    print_json(result)
    return 0


def resolve_local_path(base: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def prompt_from_args(ctx: Context, args: argparse.Namespace) -> tuple[str | None, str | None]:
    if getattr(args, "prompt_file", None):
        prompt_path = resolve_local_path(ctx.workspace, args.prompt_file)
        if not prompt_path.is_file():
            raise ArcaneForgeError(f"Prompt file does not exist: {prompt_path}")
        return prompt_path.read_text(encoding="utf-8"), str(prompt_path)
    prompt = getattr(args, "prompt", None)
    if prompt is None:
        return None, None
    prompt_dir = ensure_config_dir(ctx) / "prompts"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    prompt_hash = sha256_bytes(prompt.encode("utf-8"))
    prompt_path = prompt_dir / f"external-image-{prompt_hash[:16]}.txt"
    if not prompt_path.exists():
        prompt_path.write_text(prompt.rstrip() + "\n", encoding="utf-8")
    return prompt, str(prompt_path)


def validate_local_image(path: Path, max_bytes: int = DEFAULT_MAX_IMAGE_UPLOAD_BYTES) -> dict[str, Any]:
    if not path.is_file():
        raise ArcaneForgeError(f"Image file does not exist: {path}")
    size = path.stat().st_size
    if size <= 0:
        raise ArcaneForgeError(f"Image file is empty: {path}")
    if size > max_bytes:
        raise ArcaneForgeError(f"Image exceeds the {max_bytes}-byte upload limit: {path}")
    payload = path.read_bytes()
    width = height = 0
    image_format = ""
    mime = ""

    if payload.startswith(b"\x89PNG\r\n\x1a\n") and len(payload) >= 24:
        if payload[12:16] != b"IHDR":
            raise ArcaneForgeError(f"Malformed PNG header: {path}")
        width, height = struct.unpack(">II", payload[16:24])
        image_format, mime = "png", "image/png"
    elif payload.startswith(b"\xff\xd8"):
        position = 2
        while position + 4 <= len(payload):
            if payload[position] != 0xFF:
                position += 1
                continue
            marker = payload[position + 1]
            position += 2
            if marker in {0xD8, 0xD9}:
                continue
            if marker == 0xDA:
                break
            if position + 2 > len(payload):
                break
            segment_length = int.from_bytes(payload[position : position + 2], "big")
            if segment_length < 2 or position + segment_length > len(payload):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                if segment_length < 7:
                    break
                height = int.from_bytes(payload[position + 3 : position + 5], "big")
                width = int.from_bytes(payload[position + 5 : position + 7], "big")
                break
            position += segment_length
        image_format, mime = "jpg", "image/jpeg"
    elif len(payload) >= 30 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        chunk = payload[12:16]
        if chunk == b"VP8X":
            width = 1 + int.from_bytes(payload[24:27], "little")
            height = 1 + int.from_bytes(payload[27:30], "little")
        elif chunk == b"VP8 " and len(payload) >= 30 and payload[23:26] == b"\x9d\x01\x2a":
            width = int.from_bytes(payload[26:28], "little") & 0x3FFF
            height = int.from_bytes(payload[28:30], "little") & 0x3FFF
        elif chunk == b"VP8L" and len(payload) >= 25 and payload[20] == 0x2F:
            bits = int.from_bytes(payload[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
        image_format, mime = "webp", "image/webp"
    else:
        raise ArcaneForgeError(f"File is not a recognized PNG, JPEG, or WebP image: {path}")

    if width <= 0 or height <= 0:
        raise ArcaneForgeError(f"Could not decode valid image dimensions: {path}")
    return {
        "path": str(path),
        "bytes": size,
        "sha256": sha256_bytes(payload),
        "format": image_format,
        "content_type": mime,
        "dimensions": {"width": width, "height": height},
    }


def fetch_image_asset(ctx: Context, asset_id: str) -> dict[str, Any]:
    data = api_request(ctx, "GET", f"/assets/{asset_id}")
    if not isinstance(data, dict):
        raise ArcaneForgeError(f"Unexpected asset response for {asset_id}")
    return data


def find_or_create_image_asset(
    ctx: Context,
    project_id: str,
    *,
    name: str,
    description: str,
    tags: list[str],
    metadata: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    query = urllib.parse.urlencode({"search": name, "limit": 200, "offset": 0})
    listed = api_request(ctx, "GET", f"/{project_id}/assets?{query}")
    for asset in (listed or {}).get("assets", []):
        if asset.get("name") == name:
            return asset, False
    created = api_request(
        ctx,
        "POST",
        f"/{project_id}/assets",
        {"name": name, "description": description, "tags": tags, "metadata": metadata},
    )
    if not isinstance(created, dict):
        raise ArcaneForgeError("Unexpected image asset creation response")
    return created, True


def register_external_image(
    ctx: Context,
    asset_id: str,
    *,
    origin: str,
    prompt: str | None,
    provider: str | None,
    model: str | None,
    source_timestamp: str | None,
    metadata: dict[str, Any],
    generation_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = {
        "origin": origin,
        "prompt": prompt,
        "provider": provider,
        "model": model,
        "generation_config": generation_config or {},
        "source_timestamp": source_timestamp,
        "metadata": metadata,
    }
    body = {key: value for key, value in body.items() if value is not None}
    generation = api_request(ctx, "POST", f"/assets/{asset_id}/generations/external", body)
    if not isinstance(generation, dict) or not generation.get("id"):
        raise ArcaneForgeError("External generation registration did not return an ID")
    return generation


def build_image_multipart_upload_body(local_path: Path, content_type: str) -> tuple[str, bytes]:
    boundary = f"arcane-forge-image-{sha256_bytes(f'{local_path}:{time.time()}'.encode('utf-8'))[:24]}"
    body = b"".join(
        [
            f"--{boundary}\r\n".encode("utf-8"),
            (
                'Content-Disposition: form-data; name="file"; '
                f'filename="{multipart_escape(local_path.name)}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8"),
            local_path.read_bytes(),
            b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
    )
    return boundary, body


def upload_registered_image(ctx: Context, generation_id: str, image: dict[str, Any]) -> dict[str, Any]:
    local_path = Path(image["path"])
    boundary, body = build_image_multipart_upload_body(local_path, image["content_type"])
    headers = auth_headers(ctx)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    _, _, payload = request_bytes(
        "POST",
        api_url(ctx, f"/generations/{generation_id}/upload"),
        headers=headers,
        body=body,
        timeout=180,
    )
    try:
        result = json.loads(payload.decode("utf-8")) if payload else {}
    except json.JSONDecodeError as exc:
        raise ArcaneForgeError(f"Expected JSON from image upload, got: {payload[:200]!r}") from exc
    if not isinstance(result, dict):
        raise ArcaneForgeError("Unexpected image upload response")
    return result


def retry_upload_command(ctx: Context, generation_id: str, path: Path) -> str:
    parts = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--workspace",
        str(ctx.workspace),
        "image",
        "upload",
        "--generation-id",
        generation_id,
        "--file",
        str(path),
    ]
    return shlex.join(parts)


def cmd_image_upload(ctx: Context, args: argparse.Namespace) -> int:
    image_path = resolve_local_path(ctx.workspace, args.file)
    max_bytes = int(ctx.env.get("ARCANE_FORGE_MAX_IMAGE_UPLOAD_BYTES", DEFAULT_MAX_IMAGE_UPLOAD_BYTES))
    image = validate_local_image(image_path, max_bytes=max_bytes)
    metadata = read_json_arg(args.metadata_json, default={})
    if not isinstance(metadata, dict):
        raise ArcaneForgeError("--metadata-json must decode to an object")
    prompt, prompt_copy = prompt_from_args(ctx, args)
    generation_config = read_json_arg(args.config_json, default={})
    if not isinstance(generation_config, dict):
        raise ArcaneForgeError("--config-json must decode to an object")
    generation: dict[str, Any] | None = None
    asset_created = False

    if args.generation_id:
        generation = fetch_generation(ctx, "image", args.generation_id)
        asset = fetch_image_asset(ctx, str(generation["asset_id"]))
        project_id = str(asset["project_id"])
        requested_project_id = getattr(args, "project_id", None) or ctx.project_id
        if requested_project_id and str(requested_project_id) != project_id:
            raise ArcaneForgeError("Generation does not belong to the requested project")
    elif args.asset_id:
        asset = fetch_image_asset(ctx, args.asset_id)
        project_id = str(asset["project_id"])
        requested_project_id = getattr(args, "project_id", None) or ctx.project_id
        if requested_project_id and str(requested_project_id) != project_id:
            raise ArcaneForgeError("Existing asset does not belong to the requested project")
    else:
        project_id = require_project_id(ctx, args)
        asset, asset_created = find_or_create_image_asset(
            ctx,
            project_id,
            name=args.name,
            description=args.description or "",
            tags=tags_from_args(args),
            metadata={},
        )

    if generation is None:
        generation = register_external_image(
            ctx,
            str(asset["id"]),
            origin=args.origin,
            prompt=prompt,
            provider=args.provider,
            model=args.model,
            source_timestamp=args.source_timestamp,
            metadata=metadata,
            generation_config=generation_config,
        )

    generation_id = str(generation["id"])
    try:
        uploaded = upload_registered_image(ctx, generation_id, image)
    except Exception as exc:
        result = {
            "status": "upload_failed",
            "project_id": project_id,
            "asset_id": str(asset["id"]),
            "asset_created": asset_created,
            "generation_id": generation_id,
            "sha256": image["sha256"],
            "error": str(exc),
            "retry_command": retry_upload_command(ctx, generation_id, image_path),
        }
        print_json(result)
        return 2

    remote_generation = generation
    try:
        remote_generation = fetch_generation(ctx, "image", generation_id)
    except ArcaneForgeError:
        pass
    provenance = dict((remote_generation.get("metadata") or {}).get("provenance") or {})
    provenance.setdefault("sha256", image["sha256"])
    provenance.setdefault("original_filename", image_path.name)
    result = {
        "status": "completed",
        "project_id": project_id,
        "project": {"id": project_id},
        "asset_id": str(asset["id"]),
        "asset": asset,
        "asset_created": asset_created,
        "generation_id": generation_id,
        "generation": remote_generation,
        "public_url": uploaded.get("image_url") or remote_generation.get("image_url"),
        "sha256": image["sha256"],
        "provenance": provenance,
        "prompt_copy": prompt_copy,
    }
    if args.asset_manifest_id:
        update_manifest_asset(
            ctx.workspace,
            args.asset_manifest_id,
            {
                "backend_asset_id": str(asset["id"]),
                "backend_generation_id": generation_id,
                "local_path": str(image_path.relative_to(ctx.workspace)) if image_path.is_relative_to(ctx.workspace) else str(image_path),
                "status": "completed",
                "integration_status": "uploaded",
                "content_sha256": image["sha256"],
            },
        )
        result["asset_manifest_id"] = args.asset_manifest_id
    print_json(result)
    return 0


def load_image_upload_manifest(path: Path, max_bytes: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArcaneForgeError(f"Could not read image upload manifest {path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ArcaneForgeError("Image upload manifest must be an object with version 1")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ArcaneForgeError("Image upload manifest must contain a non-empty assets list")
    asset_keys: set[str] = set()
    entry_keys: set[str] = set()
    entries: list[dict[str, Any]] = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise ArcaneForgeError("Every manifest asset must be an object")
        asset_key = str(asset.get("key") or "").strip()
        if not asset_key or asset_key in asset_keys:
            raise ArcaneForgeError(f"Missing or duplicate asset key: {asset_key!r}")
        asset_keys.add(asset_key)
        if bool(asset.get("asset_id")) == bool(asset.get("name")):
            raise ArcaneForgeError(f"Asset {asset_key} must provide exactly one of asset_id or name")
        images = asset.get("images")
        if not isinstance(images, list) or not images:
            raise ArcaneForgeError(f"Asset {asset_key} must contain images")
        for item in images:
            if not isinstance(item, dict):
                raise ArcaneForgeError(f"Asset {asset_key} contains a non-object image")
            image_key = str(item.get("key") or "").strip()
            entry_key = f"{asset_key}/{image_key}"
            if not image_key or entry_key in entry_keys:
                raise ArcaneForgeError(f"Missing or duplicate image key: {entry_key!r}")
            entry_keys.add(entry_key)
            origin = str(item.get("origin") or "external_generated")
            if origin not in IMAGE_ORIGINS:
                raise ArcaneForgeError(f"Unsupported origin for {entry_key}: {origin}")
            file_value = str(item.get("file") or "").strip()
            if not file_value:
                raise ArcaneForgeError(f"Image {entry_key} requires file")
            image_path = resolve_local_path(path.parent, file_value)
            image_info = validate_local_image(image_path, max_bytes=max_bytes)
            prompt = item.get("prompt")
            if item.get("prompt_file"):
                prompt_path = resolve_local_path(path.parent, str(item["prompt_file"]))
                if not prompt_path.is_file():
                    raise ArcaneForgeError(f"Prompt file does not exist: {prompt_path}")
                prompt = prompt_path.read_text(encoding="utf-8")
            metadata = item.get("metadata") or {}
            if not isinstance(metadata, dict):
                raise ArcaneForgeError(f"Image metadata must be an object: {entry_key}")
            entries.append(
                {
                    "entry_key": entry_key,
                    "asset_key": asset_key,
                    "image_key": image_key,
                    "asset": asset,
                    "item": item,
                    "origin": origin,
                    "prompt": prompt,
                    "metadata": metadata,
                    "image": image_info,
                }
            )
    return manifest, entries


def append_import_ledger(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def load_import_ledger(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ArcaneForgeError(f"Invalid JSONL in {path} at line {line_number}") from exc
        if isinstance(event, dict):
            events.append(event)
    return events


def default_import_ledger_path(ctx: Context, manifest_path_value: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    return ensure_config_dir(ctx) / "import-results" / f"{manifest_path_value.stem}-{stamp}.jsonl"


def cmd_image_upload_manifest(ctx: Context, args: argparse.Namespace) -> int:
    manifest_path_value = resolve_local_path(ctx.workspace, args.input)
    max_bytes = int(ctx.env.get("ARCANE_FORGE_MAX_IMAGE_UPLOAD_BYTES", DEFAULT_MAX_IMAGE_UPLOAD_BYTES))
    manifest, entries = load_image_upload_manifest(manifest_path_value, max_bytes)
    project_id = str(args.project_id or manifest.get("project_id") or ctx.project_id or "")
    if not project_id:
        raise ArcaneForgeError("Manifest execution requires project_id, --project-id, or ARCANE_FORGE_PROJECT_ID")
    manifest_sha256 = hash_file(manifest_path_value)

    # This member-protected read verifies authentication and project membership.
    api_request(ctx, "GET", f"/{project_id}/assets?limit=1&offset=0")
    checked_assets: set[str] = set()
    for entry in entries:
        asset_id = entry["asset"].get("asset_id")
        if asset_id and str(asset_id) not in checked_assets:
            remote_asset = fetch_image_asset(ctx, str(asset_id))
            if str(remote_asset.get("project_id")) != project_id:
                raise ArcaneForgeError(f"Asset {asset_id} does not belong to project {project_id}")
            checked_assets.add(str(asset_id))

    if args.dry_run:
        print_json(
            {
                "status": "valid",
                "dry_run": True,
                "project_id": project_id,
                "manifest": str(manifest_path_value),
                "manifest_sha256": manifest_sha256,
                "assets": len(manifest["assets"]),
                "images": [
                    {
                        "key": entry["entry_key"],
                        "file": entry["image"]["path"],
                        "sha256": entry["image"]["sha256"],
                        "format": entry["image"]["format"],
                        "dimensions": entry["image"]["dimensions"],
                    }
                    for entry in entries
                ],
            }
        )
        return 0

    prior_events: list[dict[str, Any]] = []
    resume_path = resolve_local_path(ctx.workspace, args.resume_from) if args.resume_from else None
    if resume_path:
        if not resume_path.is_file():
            raise ArcaneForgeError(f"Resume ledger does not exist: {resume_path}")
        prior_events = load_import_ledger(resume_path)
        prior_start = next((event for event in prior_events if event.get("event") == "run_start"), None)
        if not prior_start or prior_start.get("manifest_sha256") != manifest_sha256:
            raise ArcaneForgeError("Resume rejected because the manifest changed")

    previous_by_entry: dict[str, dict[str, Any]] = {}
    previous_asset_ids: dict[str, str] = {}
    for event in prior_events:
        if event.get("entry_key"):
            previous_by_entry[str(event["entry_key"])] = event
        if event.get("asset_key") and event.get("asset_id"):
            previous_asset_ids[str(event["asset_key"])] = str(event["asset_id"])
    for entry in entries:
        previous = previous_by_entry.get(entry["entry_key"])
        if previous and previous.get("sha256") != entry["image"]["sha256"]:
            raise ArcaneForgeError(f"Resume rejected because input changed: {entry['entry_key']}")

    ledger_path = resolve_local_path(ctx.workspace, args.result_ledger) if args.result_ledger else default_import_ledger_path(ctx, manifest_path_value)
    if ledger_path.exists():
        raise ArcaneForgeError(f"Result ledger already exists; choose a new path: {ledger_path}")
    append_import_ledger(
        ledger_path,
        {
            "event": "run_start",
            "created_at": iso_now(),
            "manifest": str(manifest_path_value),
            "manifest_sha256": manifest_sha256,
            "project_id": project_id,
            "resume_from": str(resume_path) if resume_path else None,
        },
    )

    asset_cache: dict[str, dict[str, Any]] = {}
    completed: list[str] = []
    skipped: list[str] = []
    failed: list[dict[str, Any]] = []
    for entry in entries:
        previous = previous_by_entry.get(entry["entry_key"])
        if previous and previous.get("status") == "completed":
            skipped.append(entry["entry_key"])
            continue
        asset_key = entry["asset_key"]
        asset_spec = entry["asset"]
        asset = asset_cache.get(asset_key)
        if asset is None:
            prior_asset_id = previous_asset_ids.get(asset_key)
            try:
                if prior_asset_id:
                    asset = fetch_image_asset(ctx, prior_asset_id)
                    created = False
                elif asset_spec.get("asset_id"):
                    asset = fetch_image_asset(ctx, str(asset_spec["asset_id"]))
                    created = False
                else:
                    asset, created = find_or_create_image_asset(
                        ctx,
                        project_id,
                        name=str(asset_spec["name"]),
                        description=str(asset_spec.get("description") or ""),
                        tags=[str(tag) for tag in (asset_spec.get("tags") or [])],
                        metadata=dict(asset_spec.get("metadata") or {}),
                    )
                asset_cache[asset_key] = asset
                append_import_ledger(
                    ledger_path,
                    {
                        "event": "asset_ready",
                        "created_at": iso_now(),
                        "asset_key": asset_key,
                        "asset_id": str(asset["id"]),
                        "created": created,
                    },
                )
            except Exception as exc:
                failure = {
                    "entry_key": entry["entry_key"],
                    "sha256": entry["image"]["sha256"],
                    "status": "failed",
                    "stage": "asset",
                    "error": str(exc),
                }
                append_import_ledger(ledger_path, {"event": "failure", "created_at": iso_now(), **failure})
                failed.append(failure)
                continue

        generation_id = str(previous.get("generation_id")) if previous and previous.get("generation_id") else None
        try:
            if not generation_id:
                item = entry["item"]
                generation = register_external_image(
                    ctx,
                    str(asset["id"]),
                    origin=entry["origin"],
                    prompt=entry["prompt"],
                    provider=item.get("provider"),
                    model=item.get("model"),
                    source_timestamp=item.get("source_timestamp"),
                    metadata=entry["metadata"],
                    generation_config=dict(item.get("generation_config") or {}),
                )
                generation_id = str(generation["id"])
                append_import_ledger(
                    ledger_path,
                    {
                        "event": "generation_registered",
                        "created_at": iso_now(),
                        "entry_key": entry["entry_key"],
                        "asset_key": asset_key,
                        "asset_id": str(asset["id"]),
                        "generation_id": generation_id,
                        "sha256": entry["image"]["sha256"],
                        "status": "registered",
                    },
                )
            upload = upload_registered_image(ctx, generation_id, entry["image"])
            event = {
                "event": "upload_completed",
                "created_at": iso_now(),
                "entry_key": entry["entry_key"],
                "asset_key": asset_key,
                "asset_id": str(asset["id"]),
                "generation_id": generation_id,
                "sha256": entry["image"]["sha256"],
                "status": "completed",
                "public_url": upload.get("image_url"),
            }
            append_import_ledger(ledger_path, event)
            completed.append(entry["entry_key"])
        except Exception as exc:
            failure = {
                "event": "failure",
                "created_at": iso_now(),
                "entry_key": entry["entry_key"],
                "asset_key": asset_key,
                "asset_id": str(asset["id"]),
                "generation_id": generation_id,
                "sha256": entry["image"]["sha256"],
                "status": "failed",
                "stage": "upload" if generation_id else "registration",
                "error": str(exc),
            }
            append_import_ledger(ledger_path, failure)
            failed.append(failure)

    result = {
        "status": "completed" if not failed else "partial_failure",
        "project_id": project_id,
        "manifest": str(manifest_path_value),
        "manifest_sha256": manifest_sha256,
        "ledger": str(ledger_path),
        "completed": completed,
        "skipped_completed": skipped,
        "failed": failed,
    }
    print_json(result)
    return 0 if not failed else 2


def comment_target_args(args: argparse.Namespace) -> tuple[str, str | None]:
    resource_type = str(args.resource_type)
    resource_id = getattr(args, "resource_id", None)
    if resource_type == "project" and resource_id:
        raise ArcaneForgeError("Project comments do not accept --resource-id")
    if resource_type != "project" and not resource_id:
        raise ArcaneForgeError(f"{resource_type} comments require --resource-id")
    return resource_type, resource_id


def comment_body(ctx: Context, args: argparse.Namespace) -> str:
    if getattr(args, "body_file", None):
        path = resolve_local_path(ctx.workspace, args.body_file)
        if not path.is_file():
            raise ArcaneForgeError(f"Comment body file does not exist: {path}")
        body = path.read_text(encoding="utf-8")
    else:
        body = str(getattr(args, "body", "") or "")
    if not body.strip():
        raise ArcaneForgeError("Comment body cannot be blank")
    return body.strip()


def cmd_comments_list(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    resource_type, resource_id = comment_target_args(args)
    query_values: dict[str, Any] = {
        "resource_type": resource_type,
        "limit": args.limit,
        "offset": args.offset,
    }
    if resource_id:
        query_values["resource_id"] = resource_id
    query = urllib.parse.urlencode(query_values)
    print_json(api_request(ctx, "GET", f"/projects/{project_id}/comments?{query}"))
    return 0


def cmd_comments_add(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    resource_type, resource_id = comment_target_args(args)
    print_json(
        api_request(
            ctx,
            "POST",
            f"/projects/{project_id}/comments",
            {"resource_type": resource_type, "resource_id": resource_id, "body": comment_body(ctx, args)},
        )
    )
    return 0


def cmd_comments_edit(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    print_json(
        api_request(
            ctx,
            "PATCH",
            f"/projects/{project_id}/comments/{args.comment_id}",
            {"body": comment_body(ctx, args)},
        )
    )
    return 0


def cmd_comments_delete(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    print_json(api_request(ctx, "DELETE", f"/projects/{project_id}/comments/{args.comment_id}"))
    return 0


def cmd_generate_prompt(ctx: Context, args: argparse.Namespace, kind: str) -> int:
    paths = kind_paths(kind)
    project_id = require_project_id(ctx, args)
    asset_info = read_json_arg(args.asset_info_json, default={})
    generator_info = read_json_arg(args.generator_info_json, default={})
    print_json(
        api_request(
            ctx,
            "POST",
            f"/{project_id}/{paths['asset_collection']}/generate-prompt",
            {"asset_info": asset_info, "generator_info": generator_info},
        )
    )
    return 0


def docs_text(workspace: Path, docs_dir: str) -> str:
    root = Path(docs_dir).expanduser()
    if not root.is_absolute():
        root = workspace / root
    root = safe_workspace_output(workspace, root)
    if not root.exists():
        raise ArcaneForgeError(f"Docs directory does not exist: {root}")
    chunks: list[str] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
            safe_workspace_output(workspace, path)
            chunks.append(f"\n\n# File: {path.relative_to(root)}\n")
            chunks.append(path.read_text(encoding="utf-8", errors="replace"))
    return "".join(chunks).strip()


def cmd_assets_extract(ctx: Context, args: argparse.Namespace) -> int:
    if args.kind not in {"image", "sfx"}:
        raise ArcaneForgeError("assets extract supports --kind image or --kind sfx")
    project_id = require_project_id(ctx, args)
    paths = kind_paths(args.kind)
    endpoint = f"/{project_id}/{paths['asset_collection']}/extract"
    data = api_request(ctx, "POST", endpoint, {"file_content": docs_text(ctx.workspace, args.docs_dir)})
    if args.write_manifest:
        add_extracted_assets_to_manifest(ctx.workspace, args.kind, data)
    print_json(data)
    return 0


def iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def hash_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def safe_doc_path(path: str) -> str:
    cleaned = path.replace("\\", "/").strip()
    if not cleaned:
        raise ArcaneForgeError("Document path is required")
    normalized = posixpath.normpath(cleaned)
    if normalized.startswith("/") or ".." in normalized.split("/"):
        raise ArcaneForgeError(f"Unsafe document path: {path}")
    if not normalized.endswith(".md"):
        raise ArcaneForgeError(f"Document path must end with .md: {path}")
    return normalized


def safe_workspace_output(workspace: Path, path: Path) -> Path:
    root = workspace.resolve()
    candidate = path.absolute()
    # The user-selected root itself can be a platform alias (/var -> /private/var).
    if candidate.is_relative_to(workspace.absolute()):
        candidate = root / candidate.relative_to(workspace.absolute())
    if not candidate.is_relative_to(root) or not candidate.resolve().is_relative_to(root):
        raise ArcaneForgeError("Document/configuration path escapes the selected workspace")
    cursor = root
    for part in candidate.relative_to(root).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ArcaneForgeError("Symlinked document/configuration paths are not supported; select a regular local file")
    return candidate


def docs_root(workspace: Path) -> Path:
    return safe_workspace_output(workspace, workspace / "docs")


def config_dir(workspace: Path) -> Path:
    return safe_workspace_output(workspace, workspace / ".arcane-forge")


def sync_manifest_path(workspace: Path) -> Path:
    return safe_workspace_output(workspace, config_dir(workspace) / "sync-manifest.json")


def project_context_path(workspace: Path) -> Path:
    return safe_workspace_output(workspace, config_dir(workspace) / "project-context.json")


def design_memory_path(workspace: Path) -> Path:
    return safe_workspace_output(workspace, docs_root(workspace) / "design_memory.md")


LOCAL_BUCKET_TO_REMOTE_TYPE = {
    "established_facts": "domain_concept",
    "design_decisions": "decision",
    "user_preferences": "preference",
    "rejected_ideas": "rejection",
}

REMOTE_TYPE_TO_LOCAL_BUCKET = {
    "domain_concept": ("established_facts", "fact"),
    "decision": ("design_decisions", "decision"),
    "preference": ("user_preferences", "preference"),
    "rejection": ("rejected_ideas", "idea"),
}


def default_project_context(project_id: str | None = None) -> dict[str, Any]:
    now = iso_now()
    return {
        "version": 1,
        "project_id": project_id,
        "active_document_path": None,
        "established_facts": [],
        "design_decisions": [],
        "agent_decisions": [],
        "user_preferences": [],
        "open_questions": [],
        "rejected_ideas": [],
        "created_at": now,
        "updated_at": now,
    }


def load_project_context(workspace: Path, project_id: str | None = None) -> dict[str, Any]:
    path = project_context_path(workspace)
    if not path.exists():
        return default_project_context(project_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ArcaneForgeError(f"Project context is not a JSON object: {path}")
    base = default_project_context(project_id or str(data.get("project_id") or "") or None)
    base.update(data)
    for key in ("established_facts", "design_decisions", "agent_decisions", "user_preferences", "open_questions", "rejected_ideas"):
        if not isinstance(base.get(key), list):
            base[key] = []
    return base


def _record_text(record: Any, keys: tuple[str, ...]) -> str:
    if isinstance(record, str):
        return record.strip()
    if isinstance(record, dict):
        for key in keys:
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def normalize_text(text: str) -> str:
    lowered = text.strip().lower()
    chars = [ch if ch.isalnum() or "\u4e00" <= ch <= "\u9fff" else " " for ch in lowered]
    return " ".join("".join(chars).split())


def match_tokens(text: str) -> set[str]:
    stopwords = {
        "a", "an", "the", "is", "are", "be", "to", "of", "for", "in", "on",
        "and", "or", "if", "then", "should", "could", "would", "can", "will",
        "do", "does", "did", "what", "which", "when", "where", "why", "how",
        "whether", "need", "needs", "should", "吗", "呢", "是否", "应该", "需要",
    }
    normalized = normalize_text(text)
    tokens = {token for token in normalized.split() if len(token) >= 2 and token not in stopwords}
    compact = normalized.replace(" ", "")
    if any("\u4e00" <= ch <= "\u9fff" for ch in compact):
        tokens.update(compact[idx : idx + 2] for idx in range(max(0, len(compact) - 1)))
    return {token for token in tokens if token and token not in stopwords}


def question_resolved(question: str, answer: str) -> bool:
    q_norm = normalize_text(question)
    a_norm = normalize_text(answer)
    if not q_norm or not a_norm:
        return False
    if q_norm in a_norm or a_norm in q_norm:
        return True
    q_tokens = match_tokens(question)
    a_tokens = match_tokens(answer)
    if not q_tokens or not a_tokens:
        return False
    overlap = len(q_tokens & a_tokens)
    if overlap == 0:
        return False
    if len(q_tokens) <= 2:
        return overlap == len(q_tokens)
    return overlap >= 2 and (overlap / len(q_tokens)) >= 0.55


def normalize_record(raw: Any, text_key: str, fallback_keys: tuple[str, ...]) -> dict[str, Any] | None:
    text = _record_text(raw, (text_key, *fallback_keys, "content", "text"))
    if not text:
        return None
    if isinstance(raw, dict):
        record = dict(raw)
    else:
        record = {}
    record[text_key] = text
    record.setdefault("source", "local")
    record.setdefault("updated_at", iso_now())
    return record


def merge_record_list(
    existing: list[Any],
    incoming: list[Any],
    text_key: str,
    fallback_keys: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: dict[str, int] = {}

    for raw in [*existing, *incoming]:
        record = normalize_record(raw, text_key, fallback_keys)
        if not record:
            continue
        key = normalize_text(str(record[text_key]))
        if not key:
            continue
        if key in seen:
            current = result[seen[key]]
            if text_key == "question":
                rank = {"low": 0, "medium": 1, "high": 2}
                new_priority = str(record.get("priority") or "medium")
                old_priority = str(current.get("priority") or "medium")
                if rank.get(new_priority, 1) > rank.get(old_priority, 1):
                    current["priority"] = new_priority
            continue
        seen[key] = len(result)
        result.append(record)
    return result


def merge_project_context(existing: dict[str, Any], incoming: dict[str, Any], *, replace: bool = False) -> dict[str, Any]:
    if replace:
        merged = default_project_context(str(incoming.get("project_id") or existing.get("project_id") or "") or None)
        merged.update(incoming)
        # Remote replacement has no representation for local-only delegated choices.
        # Explicit local imports may replace this bucket; remote pulls must preserve it.
        if "agent_decisions" not in incoming:
            merged["agent_decisions"] = list(existing.get("agent_decisions") or [])
    else:
        merged = dict(existing)
        if incoming.get("project_id"):
            merged["project_id"] = incoming["project_id"]
        if incoming.get("active_document_path"):
            merged["active_document_path"] = safe_doc_path(str(incoming["active_document_path"]))
        merged["established_facts"] = merge_record_list(
            list(existing.get("established_facts") or []),
            list(incoming.get("established_facts") or []),
            "fact",
        )
        merged["design_decisions"] = merge_record_list(
            list(existing.get("design_decisions") or []),
            list(incoming.get("design_decisions") or []),
            "decision",
        )
        merged["agent_decisions"] = merge_record_list(
            list(existing.get("agent_decisions") or []),
            list(incoming.get("agent_decisions") or []),
            "decision",
        )
        merged["user_preferences"] = merge_record_list(
            list(existing.get("user_preferences") or []),
            list(incoming.get("user_preferences") or []),
            "preference",
        )
        merged["open_questions"] = merge_record_list(
            list(existing.get("open_questions") or []),
            list(incoming.get("open_questions") or []),
            "question",
        )
        merged["rejected_ideas"] = merge_record_list(
            list(existing.get("rejected_ideas") or []),
            list(incoming.get("rejected_ideas") or []),
            "idea",
            ("rejection",),
        )

    answers = [
        _record_text(item, ("fact", "content", "text"))
        for item in merged.get("established_facts", [])
    ] + [
        _record_text(item, ("decision", "content", "text"))
        for item in merged.get("design_decisions", [])
    ]
    filtered_questions = []
    closed_questions = []
    for question in merged.get("open_questions", []) or []:
        question_text = _record_text(question, ("question", "content", "text"))
        if question_text and any(question_resolved(question_text, answer) for answer in answers if answer):
            closed_questions.append({**question, "closed_at": iso_now(), "closed_reason": "answered_by_context"})
            continue
        filtered_questions.append(question)
    merged["open_questions"] = filtered_questions[:12]
    if closed_questions:
        extra = dict(merged.get("extra") or {})
        extra["closed_open_questions"] = [*(extra.get("closed_open_questions") or []), *closed_questions]
        merged["extra"] = extra
    merged["version"] = int(merged.get("version") or 1)
    merged["updated_at"] = iso_now()
    merged.setdefault("created_at", iso_now())
    return merged


def render_design_memory(context: dict[str, Any]) -> str:
    def lines_for(items: list[Any], keys: tuple[str, ...]) -> list[str]:
        lines = []
        for item in items:
            text = _record_text(item, keys)
            if text:
                lines.append(f"- {text}")
        return lines or ["- None recorded."]

    parts = [
        "# Design Memory",
        "",
        f"*Last Updated: {context.get('updated_at') or iso_now()}*",
        "",
        f"- Project ID: {context.get('project_id') or 'unknown'}",
        f"- Active Document: {context.get('active_document_path') or 'not set'}",
        "",
        "## Established Facts",
        *lines_for(context.get("established_facts") or [], ("fact", "content", "text")),
        "",
        "## Human-Approved Design Decisions",
        *lines_for(context.get("design_decisions") or [], ("decision", "content", "text")),
        "",
        "## Agent-Selected Decisions (Pending Human Review)",
        "These can guide an explicitly delegated build, but are not human approval.",
        *lines_for(context.get("agent_decisions") or [], ("decision", "content", "text")),
        "",
        "## User Preferences",
        *lines_for(context.get("user_preferences") or [], ("preference", "content", "text")),
        "",
        "## Open Questions",
        *lines_for(context.get("open_questions") or [], ("question", "content", "text")),
        "",
        "## Rejected Ideas",
        *lines_for(context.get("rejected_ideas") or [], ("idea", "rejection", "content", "text")),
        "",
    ]
    return "\n".join(parts)


def save_project_context(workspace: Path, context: dict[str, Any], *, write_memory_doc: bool = True) -> None:
    config_dir(workspace).mkdir(parents=True, exist_ok=True)
    project_context_path(workspace).write_text(
        json.dumps(context, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if write_memory_doc:
        docs_root(workspace).mkdir(parents=True, exist_ok=True)
        design_memory_path(workspace).write_text(render_design_memory(context), encoding="utf-8")
        sys.path.insert(0, str(skill_scripts_directory()))
        from render_docs import render_existing
        render_existing(design_memory_path(workspace))


def load_sync_manifest(workspace: Path, project_id: str | None = None) -> dict[str, Any]:
    path = sync_manifest_path(workspace)
    if not path.exists():
        return {"version": 1, "project_id": project_id, "docs": {}, "context": {}, "updated_at": iso_now()}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ArcaneForgeError(f"Sync manifest is not a JSON object: {path}")
    data.setdefault("version", 1)
    data.setdefault("project_id", project_id)
    data.setdefault("docs", {})
    data.setdefault("context", {})
    return data


def save_sync_manifest(workspace: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = iso_now()
    config_dir(workspace).mkdir(parents=True, exist_ok=True)
    sync_manifest_path(workspace).write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def with_query(path: str, params: dict[str, Any]) -> str:
    clean = {key: value for key, value in params.items() if value is not None and value != ""}
    if not clean:
        return path
    return f"{path}?{urllib.parse.urlencode(clean)}"


def fetch_remote_project_context(
    ctx: Context,
    project_id: str,
    *,
    type_filter: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    cursor: str | None = None
    items: list[dict[str, Any]] = []
    project_memory_version: int | None = None
    while True:
        path = with_query(
            f"/projects/{project_id}/project-context",
            {"limit": limit, "cursor": cursor, "type": type_filter, "q": query},
        )
        data = api_request_v2(ctx, "GET", path)
        if not isinstance(data, dict):
            raise ArcaneForgeError("Unexpected project-context list response")
        raw_items = data.get("items") or []
        if not isinstance(raw_items, list):
            raise ArcaneForgeError("Unexpected project-context items response")
        items.extend(item for item in raw_items if isinstance(item, dict))
        if data.get("project_memory_version") is not None:
            project_memory_version = int(data["project_memory_version"])
        cursor = str(data.get("next_cursor") or "").strip() or None
        if not cursor:
            break
    return {"items": items, "project_memory_version": project_memory_version}


def remote_entries_to_project_context(project_id: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    context = default_project_context(project_id)
    for entry in entries:
        remote_type = str(entry.get("type") or "").strip()
        mapping = REMOTE_TYPE_TO_LOCAL_BUCKET.get(remote_type)
        content = str(entry.get("content") or "").strip()
        if not mapping or not content:
            continue
        bucket, text_key = mapping
        context[bucket].append(
            {
                text_key: content,
                "source": "remote",
                "remote_entry_id": entry.get("id"),
                "remote_type": remote_type,
                "remote_status": entry.get("status"),
                "source_session_id": entry.get("source_session_id"),
                "source_history_index": entry.get("source_history_index"),
                "original_text": entry.get("original_text"),
                "created_at": entry.get("created_at"),
            }
        )
    return context


def local_context_entries_for_remote(context: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for bucket, remote_type in LOCAL_BUCKET_TO_REMOTE_TYPE.items():
        text_key = REMOTE_TYPE_TO_LOCAL_BUCKET[remote_type][1]
        for index, item in enumerate(context.get(bucket) or []):
            content = _record_text(item, (text_key, "content", "text"))
            if not content:
                continue
            entries.append(
                {
                    "type": remote_type,
                    "content": content,
                    "original_text": _record_text(item, ("original_text",)) or None,
                    "local_bucket": bucket,
                    "local_index": index,
                }
            )
    for index, item in enumerate(context.get("open_questions") or []):
        question = _record_text(item, ("question", "content", "text"))
        if question:
            skipped.append(
                {
                    "local_bucket": "open_questions",
                    "local_index": index,
                    "reason": "remote_project_context_has_no_question_type",
                    "content": question,
                }
            )
    for index, item in enumerate(context.get("agent_decisions") or []):
        content = _record_text(item, ("decision", "content", "text"))
        if content:
            skipped.append({"local_bucket": "agent_decisions", "local_index": index,
                            "reason": "agent_selected_not_human_approved", "content": content})
    return entries, skipped


def session_context_to_project_context(project_id: str | None, data: dict[str, Any]) -> dict[str, Any]:
    context = default_project_context(project_id)
    for item in data.get("established_facts") or []:
        text = _record_text(item, ("fact", "content", "text", "value"))
        if text:
            context["established_facts"].append({"fact": text, "source": "session_context"})
    for item in data.get("design_decisions") or []:
        text = _record_text(item, ("decision", "content", "text", "value"))
        if text:
            context["design_decisions"].append({"decision": text, "source": "session_context"})
    for item in data.get("user_preferences") or []:
        text = _record_text(item, ("preference", "content", "text", "value"))
        if text:
            context["user_preferences"].append({"preference": text, "source": "session_context"})
    for item in data.get("open_questions") or []:
        text = _record_text(item, ("question", "content", "text", "value"))
        if text:
            priority = item.get("priority") if isinstance(item, dict) else None
            context["open_questions"].append(
                {"question": text, "priority": priority or "medium", "source": "session_context"}
            )
    return context


def context_compare_records(context: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    records: dict[tuple[str, str], dict[str, Any]] = {}
    for bucket, remote_type in LOCAL_BUCKET_TO_REMOTE_TYPE.items():
        text_key = REMOTE_TYPE_TO_LOCAL_BUCKET[remote_type][1]
        for item in context.get(bucket) or []:
            content = _record_text(item, (text_key, "content", "text"))
            normalized = normalize_text(content)
            if not normalized:
                continue
            records[(remote_type, normalized)] = {
                "type": remote_type,
                "content": content,
                "local_bucket": bucket,
            }
    return records


def summarize_project_context_diff(local: dict[str, Any], remote_entries: list[dict[str, Any]]) -> dict[str, Any]:
    remote_context = remote_entries_to_project_context(str(local.get("project_id") or ""), remote_entries)
    local_records = context_compare_records(local)
    remote_records = context_compare_records(remote_context)
    local_keys = set(local_records)
    remote_keys = set(remote_records)
    return {
        "in_both": [local_records[key] for key in sorted(local_keys & remote_keys)],
        "local_only": [local_records[key] for key in sorted(local_keys - remote_keys)],
        "remote_only": [remote_records[key] for key in sorted(remote_keys - local_keys)],
        "local_only_agent_decisions": local.get("agent_decisions") or [],
        "local_only_open_questions": [
            {
                "question": _record_text(item, ("question", "content", "text")),
                "priority": item.get("priority") if isinstance(item, dict) else None,
            }
            for item in local.get("open_questions") or []
            if _record_text(item, ("question", "content", "text"))
        ],
    }


def remote_context_hash(entries: list[dict[str, Any]]) -> str:
    normalized = [
        {
            "id": entry.get("id"),
            "type": entry.get("type"),
            "content": entry.get("content"),
            "status": entry.get("status"),
            "created_at": entry.get("created_at"),
        }
        for entry in sorted(entries, key=lambda item: str(item.get("id") or ""))
    ]
    return sha256_bytes(json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def update_context_manifest(
    workspace: Path,
    manifest: dict[str, Any],
    *,
    remote_entries: list[dict[str, Any]] | None = None,
    project_memory_version: int | None = None,
    local_hash: str | None = None,
    last_pulled: bool = False,
    last_uploaded: bool = False,
) -> None:
    context_meta = manifest.setdefault("context", {})
    if project_memory_version is not None:
        context_meta["project_memory_version"] = project_memory_version
    if remote_entries is not None:
        context_meta["remote_hash"] = remote_context_hash(remote_entries)
        context_meta["remote_entry_ids"] = sorted(str(entry.get("id")) for entry in remote_entries if entry.get("id"))
    if local_hash is not None:
        context_meta["local_hash"] = local_hash
    if last_pulled:
        context_meta["last_pulled_at"] = iso_now()
        if local_hash:
            context_meta["last_pulled_hash"] = local_hash
    if last_uploaded:
        context_meta["last_uploaded_at"] = iso_now()
        if local_hash:
            context_meta["last_uploaded_hash"] = local_hash
    save_sync_manifest(workspace, manifest)


def scan_local_docs(workspace: Path, selected: list[str] | None = None) -> dict[str, dict[str, Any]]:
    root = docs_root(workspace)
    selected_set = {safe_doc_path(path) for path in selected or []}
    if not root.exists():
        return {}
    docs: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*.md")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        rel = safe_doc_path(rel)
        if selected_set and rel not in selected_set:
            continue
        safe_workspace_output(workspace, path)
        docs[rel] = {"path": path, "hash": hash_file(path)}
    return docs


def normalize_remote_kb_entry(item: dict[str, Any]) -> dict[str, Any] | None:
    document_name = str(item.get("document_name") or item.get("filename") or "").strip()
    if not document_name:
        return None
    return {
        "id": item.get("id"),
        "document_name": document_name,
        "file_type": item.get("file_type"),
        "entry_type": item.get("entry_type") or "document",
        "authority_level": item.get("authority_level") or "reference",
        "created_at": item.get("created_at"),
        "status": item.get("status") or item.get("processing_status") or "",
        "has_storage": bool(
            item.get("has_storage")
            or item.get("storage_file_key")
            or item.get("storage_public_url")
            or item.get("download_url")
        ),
        "content_type": item.get("content_type"),
        "original_file_size": item.get("original_file_size"),
    }


def list_remote_kb_entries(ctx: Context, project_id: str) -> list[dict[str, Any]]:
    data = api_request(ctx, "GET", f"/projects/{project_id}/files")
    files = data.get("files") if isinstance(data, dict) else data
    if not isinstance(files, list):
        raise ArcaneForgeError("Unexpected project files list response")
    entries: list[dict[str, Any]] = []
    for item in files:
        if not isinstance(item, dict):
            continue
        entry = normalize_remote_kb_entry(item)
        if entry:
            entries.append(entry)
    return entries


def parse_remote_time(value: Any) -> float:
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def remote_id_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def remote_id_number(value: Any) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def remote_entry_sort_key(entry: dict[str, Any]) -> tuple[float, int, str]:
    entry_id = entry.get("id")
    return (parse_remote_time(entry.get("created_at")), remote_id_number(entry_id), str(entry_id or ""))


def is_remote_kb_document(entry: dict[str, Any]) -> bool:
    return str(entry.get("entry_type") or "document") == "document"


def is_remote_kb_ready(entry: dict[str, Any]) -> bool:
    status = str(entry.get("status") or "").strip().lower()
    return bool(entry.get("has_storage")) and status in {"", "completed"}


def resolve_active_kb_entries(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if not is_remote_kb_document(entry):
            continue
        document_name = str(entry.get("document_name") or "").strip()
        if not document_name:
            continue
        grouped.setdefault(document_name, []).append(entry)

    active: dict[str, dict[str, Any]] = {}
    for document_name, group in grouped.items():
        non_deprecated = [entry for entry in group if entry.get("authority_level") != "deprecated"]
        candidates = non_deprecated or group
        active[document_name] = max(candidates, key=remote_entry_sort_key)
    return active


def remote_doc_path(document_name: str) -> str | None:
    try:
        return safe_doc_path(document_name)
    except ArcaneForgeError:
        return None


def remote_kb_docs_by_path(ctx: Context, project_id: str) -> dict[str, dict[str, Any]]:
    active = resolve_active_kb_entries(list_remote_kb_entries(ctx, project_id))
    result: dict[str, dict[str, Any]] = {}
    for entry in active.values():
        rel = remote_doc_path(str(entry.get("document_name") or ""))
        if not rel:
            continue
        existing = result.get(rel)
        if not existing or remote_entry_sort_key(entry) > remote_entry_sort_key(existing):
            result[rel] = entry
    return result


def resolve_kb_pull_targets(entries: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    targets: dict[str, dict[str, Any]] = {}
    skipped_collision: list[str] = []
    for entry in entries:
        rel = remote_doc_path(str(entry.get("document_name") or ""))
        if not rel:
            continue
        existing = targets.get(rel)
        if not existing:
            targets[rel] = entry
            continue
        if remote_entry_sort_key(entry) > remote_entry_sort_key(existing):
            skipped_collision.append(str(existing.get("document_name") or rel))
            targets[rel] = entry
        else:
            skipped_collision.append(str(entry.get("document_name") or rel))
    return targets, skipped_collision


def get_kb_download_url(ctx: Context, project_id: str, file_id: Any) -> str:
    data = api_request(ctx, "GET", f"/projects/{project_id}/files/{file_id}/download")
    if not isinstance(data, dict) or not isinstance(data.get("download_url"), str):
        raise ArcaneForgeError(f"Missing signed download URL for file {file_id}")
    return data["download_url"]


def download_bytes_for_url(url: str) -> bytes:
    _, _, payload = request_bytes("GET", url)
    return payload


def multipart_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")


def build_multipart_upload_body(local_path: Path, document_name: str) -> tuple[str, bytes]:
    boundary = f"arcane-forge-{sha256_bytes(f'{local_path}:{document_name}:{time.time()}'.encode('utf-8'))[:24]}"
    content_type = mimetypes.guess_type(str(local_path))[0] or "application/octet-stream"
    filename = local_path.name
    chunks = [
        f"--{boundary}\r\n".encode("utf-8"),
        (
            'Content-Disposition: form-data; name="file"; '
            f'filename="{multipart_escape(filename)}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8"),
        local_path.read_bytes(),
        b"\r\n",
        f"--{boundary}\r\n".encode("utf-8"),
        b'Content-Disposition: form-data; name="filename"\r\n\r\n',
        document_name.encode("utf-8"),
        b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    return boundary, b"".join(chunks)


def upload_kb_doc(ctx: Context, project_id: str, local_path: Path, document_name: str) -> Any:
    boundary, body = build_multipart_upload_body(local_path, document_name)
    headers = auth_headers(ctx)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    _, _, payload = request_bytes(
        "POST",
        api_url(ctx, f"/projects/{project_id}/files"),
        headers=headers,
        body=body,
    )
    if not payload:
        return None
    try:
        return json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ArcaneForgeError(f"Expected JSON from KB upload, got: {payload[:200]!r}") from exc


def merge_doc_manifest_entry(entry: dict[str, Any] | None, patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(entry or {})
    for legacy_key in ("remote_slug", "remote_version"):
        merged.pop(legacy_key, None)
    for key, value in patch.items():
        if value is not None:
            merged[key] = value
    return merged


def classify_doc_sync(
    *,
    local_hash: str | None,
    remote_doc: dict[str, Any] | None,
    manifest_entry: dict[str, Any] | None,
) -> str:
    manifest_entry = manifest_entry or {}
    baseline = manifest_entry.get("last_uploaded_hash") or manifest_entry.get("last_pulled_hash")
    local_changed = bool(local_hash and local_hash != baseline)
    remote_exists = remote_doc is not None
    tracked_id = remote_id_text(manifest_entry.get("remote_file_id"))
    remote_id = remote_id_text((remote_doc or {}).get("id"))
    remote_changed = bool(remote_exists and tracked_id is not None and remote_id != tracked_id)

    if remote_doc and not is_remote_kb_ready(remote_doc):
        return "online_not_ready"
    if local_hash and remote_exists and not manifest_entry:
        return "needs_review"
    if local_changed and remote_changed:
        return "needs_review"
    if local_hash and not remote_exists:
        return "needs_push"
    if remote_exists and not local_hash:
        return "needs_pull"
    if remote_changed:
        return "needs_pull"
    if local_changed:
        return "needs_push"
    return "in_sync"


def cmd_docs_status(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    manifest = load_sync_manifest(ctx.workspace, project_id)
    local_docs = scan_local_docs(ctx.workspace)
    remote_docs = remote_kb_docs_by_path(ctx, project_id)
    all_paths = sorted({*local_docs.keys(), *remote_docs.keys(), *(manifest.get("docs") or {}).keys()})
    buckets = {"in_sync": [], "needs_push": [], "needs_pull": [], "needs_review": [], "online_not_ready": []}
    for rel in all_paths:
        status = classify_doc_sync(
            local_hash=(local_docs.get(rel) or {}).get("hash"),
            remote_doc=remote_docs.get(rel),
            manifest_entry=(manifest.get("docs") or {}).get(rel),
        )
        buckets[status].append(rel)
    print_json(
        {
            "project_id": project_id,
            "manifest_path": str(sync_manifest_path(ctx.workspace)),
            "docs_root": str(docs_root(ctx.workspace)),
            "counts": {key: len(value) for key, value in buckets.items()},
            "examples": {key: value[:10] for key, value in buckets.items()},
        }
    )
    return 0


def cmd_docs_pull(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    manifest = load_sync_manifest(ctx.workspace, project_id)
    docs_meta = manifest.setdefault("docs", {})
    active_entries = list(resolve_active_kb_entries(list_remote_kb_entries(ctx, project_id)).values())
    remote_docs, skipped_collision = resolve_kb_pull_targets(active_entries)
    selected = {safe_doc_path(path) for path in args.path or []}
    pulled: list[str] = []
    skipped_conflicts: list[str] = []
    skipped_not_ready: list[str] = []
    failed: list[dict[str, str]] = []

    for rel, remote_doc in sorted(remote_docs.items()):
        if selected and rel not in selected:
            continue
        if not is_remote_kb_ready(remote_doc):
            skipped_not_ready.append(rel)
            continue
        local_path = safe_workspace_output(ctx.workspace, docs_root(ctx.workspace) / rel)
        entry = docs_meta.get(rel) or {}
        if local_path.exists() and not args.force:
            local_hash = hash_file(local_path)
            safe_hashes = {entry.get("last_pulled_hash"), entry.get("last_uploaded_hash")}
            if local_hash not in safe_hashes:
                skipped_conflicts.append(rel)
                continue
        try:
            download_url = get_kb_download_url(ctx, project_id, remote_doc.get("id"))
            content = download_bytes_for_url(download_url)
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(content)
            sys.path.insert(0, str(skill_scripts_directory()))
            from render_docs import render_existing
            render_existing(local_path)
            local_hash = hash_file(local_path)
            docs_meta[rel] = merge_doc_manifest_entry(
                entry,
                {
                    "file_path": rel,
                    "document_name": remote_doc.get("document_name") or rel,
                    "remote_file_id": remote_doc.get("id"),
                    "remote_created_at": remote_doc.get("created_at"),
                    "remote_authority_level": remote_doc.get("authority_level"),
                    "local_hash": local_hash,
                    "last_pulled_hash": local_hash,
                    "last_downloaded_at": iso_now(),
                },
            )
            pulled.append(rel)
        except Exception as exc:
            failed.append({"path": rel, "error": str(exc)})

    save_sync_manifest(ctx.workspace, manifest)
    print_json(
        {
            "project_id": project_id,
            "pulled": pulled,
            "skipped_conflicts": skipped_conflicts,
            "skipped_not_ready": skipped_not_ready,
            "skipped_collision": skipped_collision,
            "failed": failed,
        }
    )
    return 0 if not failed else 2


def cmd_docs_push(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    manifest = load_sync_manifest(ctx.workspace, project_id)
    docs_meta = manifest.setdefault("docs", {})
    local_docs = scan_local_docs(ctx.workspace, args.path)
    active_before = resolve_active_kb_entries(list_remote_kb_entries(ctx, project_id))
    pushed: list[str] = []
    skipped_unchanged: list[str] = []
    skipped_conflicts: list[str] = []
    failed: list[dict[str, str]] = []
    uploaded_document_names: dict[str, str] = {}

    for rel, local in sorted(local_docs.items()):
        entry = docs_meta.get(rel) or {}
        local_hash = local["hash"]
        baseline = entry.get("last_uploaded_hash") or entry.get("last_pulled_hash")
        if baseline == local_hash:
            skipped_unchanged.append(rel)
            continue

        document_name = str(entry.get("document_name") or entry.get("file_path") or rel)
        remote_doc = active_before.get(document_name)
        tracked_id = remote_id_text(entry.get("remote_file_id"))
        remote_id = remote_id_text((remote_doc or {}).get("id"))
        if remote_doc and (tracked_id is None or remote_id != tracked_id) and not args.force:
            skipped_conflicts.append(rel)
            continue

        try:
            local_path = local["path"]
            upload_kb_doc(ctx, project_id, local_path, document_name)
            uploaded_document_names[rel] = document_name
            pushed.append(rel)
        except Exception as exc:
            failed.append({"path": rel, "error": str(exc)})

    active_after = active_before
    if pushed:
        active_after = resolve_active_kb_entries(list_remote_kb_entries(ctx, project_id))

    for rel in pushed:
        local = local_docs[rel]
        entry = docs_meta.get(rel) or {}
        document_name = uploaded_document_names[rel]
        remote_doc = active_after.get(document_name) or active_before.get(document_name) or {}
        docs_meta[rel] = merge_doc_manifest_entry(
            entry,
            {
                "file_path": rel,
                "document_name": document_name,
                "remote_file_id": remote_doc.get("id"),
                "remote_created_at": remote_doc.get("created_at"),
                "remote_authority_level": remote_doc.get("authority_level"),
                "local_hash": local["hash"],
                "last_uploaded_hash": local["hash"],
                "last_uploaded_at": iso_now(),
            },
        )

    save_sync_manifest(ctx.workspace, manifest)
    print_json(
        {
            "project_id": project_id,
            "pushed": pushed,
            "skipped_unchanged": skipped_unchanged,
            "skipped_conflicts": skipped_conflicts,
            "failed": failed,
        }
    )
    return 0 if not failed else 2


def read_context_input(workspace: Path, args: argparse.Namespace) -> dict[str, Any]:
    if args.input:
        source = Path(args.input).expanduser()
        if not source.is_absolute():
            source = workspace / source
        data = json.loads(source.read_text(encoding="utf-8"))
    elif args.json:
        data = read_json_arg(args.json, default={})
    else:
        raise ArcaneForgeError("Provide --input or --json")
    if not isinstance(data, dict):
        raise ArcaneForgeError("Imported context must be a JSON object")
    return data


def cmd_context_import(ctx: Context, args: argparse.Namespace) -> int:
    project_id = getattr(args, "project_id", None) or ctx.project_id
    existing = load_project_context(ctx.workspace, project_id)
    incoming = read_context_input(ctx.workspace, args)
    if project_id and not incoming.get("project_id"):
        incoming["project_id"] = project_id
    merged = merge_project_context(existing, incoming, replace=args.replace)
    save_project_context(ctx.workspace, merged)
    print_json(
        {
            "context_path": str(project_context_path(ctx.workspace)),
            "design_memory_path": str(design_memory_path(ctx.workspace)),
            "counts": {
                "established_facts": len(merged.get("established_facts") or []),
                "design_decisions": len(merged.get("design_decisions") or []),
                "user_preferences": len(merged.get("user_preferences") or []),
                "open_questions": len(merged.get("open_questions") or []),
                "rejected_ideas": len(merged.get("rejected_ideas") or []),
            },
        }
    )
    return 0


def cmd_context_export(ctx: Context, args: argparse.Namespace) -> int:
    project_id = getattr(args, "project_id", None) or ctx.project_id
    context = load_project_context(ctx.workspace, project_id)
    save_project_context(ctx.workspace, context)
    output_path = None
    if args.output:
        output = Path(args.output).expanduser()
        if not output.is_absolute():
            output = ctx.workspace / output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(context, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        output_path = str(output)
    print_json(
        {
            "context_path": str(project_context_path(ctx.workspace)),
            "design_memory_path": str(design_memory_path(ctx.workspace)),
            "output": output_path,
            "project_id": context.get("project_id"),
        }
    )
    return 0


def cmd_context_status(ctx: Context, args: argparse.Namespace) -> int:
    project_id = getattr(args, "project_id", None) or ctx.project_id
    context = load_project_context(ctx.workspace, project_id)
    result: dict[str, Any] = {
        "context_path": str(project_context_path(ctx.workspace)),
        "design_memory_path": str(design_memory_path(ctx.workspace)),
        "manifest_path": str(sync_manifest_path(ctx.workspace)),
        "exists": project_context_path(ctx.workspace).exists(),
        "project_id": context.get("project_id"),
        "updated_at": context.get("updated_at"),
        "counts": {
            "established_facts": len(context.get("established_facts") or []),
            "design_decisions": len(context.get("design_decisions") or []),
            "agent_decisions": len(context.get("agent_decisions") or []),
            "user_preferences": len(context.get("user_preferences") or []),
            "open_questions": len(context.get("open_questions") or []),
            "rejected_ideas": len(context.get("rejected_ideas") or []),
        },
        "remote_sync": {
            "status": "configured" if project_id else "missing_project_id",
            "list_route": "/api/v2/design-agent/projects/{project_id}/project-context",
            "extract_route": "/api/v2/design-agent/sessions/{session_id}/knowledge/extract",
            "supported_remote_types": sorted(set(LOCAL_BUCKET_TO_REMOTE_TYPE.values())),
            "local_only_buckets": ["open_questions", "agent_decisions"],
        },
    }
    if getattr(args, "remote", False):
        if not project_id:
            raise ArcaneForgeError("Provide --project-id or ARCANE_FORGE_PROJECT_ID for --remote")
        remote = fetch_remote_project_context(ctx, str(project_id), limit=args.limit)
        by_type: dict[str, int] = {}
        for item in remote["items"]:
            remote_type = str(item.get("type") or "unknown")
            by_type[remote_type] = by_type.get(remote_type, 0) + 1
        result["remote_sync"].update(
            {
                "status": "reachable",
                "project_memory_version": remote.get("project_memory_version"),
                "remote_count": len(remote["items"]),
                "remote_counts_by_type": by_type,
            }
        )
    print_json(result)
    return 0


def cmd_context_list(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    data = fetch_remote_project_context(ctx, project_id, type_filter=args.type, query=args.query, limit=args.limit)
    print_json({"project_id": project_id, **data})
    return 0


def cmd_context_create(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    body = {"type": args.type, "content": args.content}
    if args.original_text:
        body["original_text"] = args.original_text
    print_json(api_request_v2(ctx, "POST", f"/projects/{project_id}/project-context", body))
    return 0


def cmd_context_update(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    body: dict[str, Any] = {}
    if args.content is not None:
        body["content"] = args.content
    if args.type is not None:
        body["type"] = args.type
    if args.version is not None:
        body["version"] = args.version
    if not body:
        raise ArcaneForgeError("Provide --content, --type, or --version")
    print_json(api_request_v2(ctx, "PATCH", f"/projects/{project_id}/project-context/{args.entry_id}", body))
    return 0


def cmd_context_delete(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    print_json(api_request_v2(ctx, "DELETE", f"/projects/{project_id}/project-context/{args.entry_id}"))
    return 0


def cmd_context_pull(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    remote = fetch_remote_project_context(ctx, project_id, limit=args.limit)
    existing = load_project_context(ctx.workspace, project_id)
    incoming = remote_entries_to_project_context(project_id, remote["items"])
    incoming["agent_decisions"] = list(existing.get("agent_decisions") or [])
    merged = merge_project_context(existing, incoming, replace=args.replace)
    save_project_context(ctx.workspace, merged)
    local_hash = hash_file(project_context_path(ctx.workspace))
    manifest = load_sync_manifest(ctx.workspace, project_id)
    update_context_manifest(
        ctx.workspace,
        manifest,
        remote_entries=remote["items"],
        project_memory_version=remote.get("project_memory_version"),
        local_hash=local_hash,
        last_pulled=True,
    )
    print_json(
        {
            "project_id": project_id,
            "pulled": len(remote["items"]),
            "project_memory_version": remote.get("project_memory_version"),
            "context_path": str(project_context_path(ctx.workspace)),
            "design_memory_path": str(design_memory_path(ctx.workspace)),
            "local_only_buckets": ["open_questions", "agent_decisions"],
        }
    )
    return 0


def cmd_context_push(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    context = load_project_context(ctx.workspace, project_id)
    entries, unsupported = local_context_entries_for_remote(context)
    remote = fetch_remote_project_context(ctx, project_id, limit=args.limit)
    existing_keys = {
        (str(item.get("type") or ""), normalize_text(str(item.get("content") or "")))
        for item in remote["items"]
    }
    created: list[dict[str, Any]] = []
    skipped_existing: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []

    for entry in entries:
        key = (entry["type"], normalize_text(entry["content"]))
        if key in existing_keys:
            skipped_existing.append({"type": entry["type"], "content": entry["content"]})
            continue
        body = {"type": entry["type"], "content": entry["content"]}
        if entry.get("original_text"):
            body["original_text"] = entry["original_text"]
        try:
            created_entry = api_request_v2(ctx, "POST", f"/projects/{project_id}/project-context", body)
            if isinstance(created_entry, dict):
                created.append(created_entry)
                existing_keys.add(key)
        except Exception as exc:
            failed.append({"type": entry["type"], "content": entry["content"], "error": str(exc)})

    refreshed = fetch_remote_project_context(ctx, project_id, limit=args.limit)
    save_project_context(ctx.workspace, context)
    local_hash = hash_file(project_context_path(ctx.workspace))
    manifest = load_sync_manifest(ctx.workspace, project_id)
    update_context_manifest(
        ctx.workspace,
        manifest,
        remote_entries=refreshed["items"],
        project_memory_version=refreshed.get("project_memory_version"),
        local_hash=local_hash,
        last_uploaded=bool(created),
    )
    print_json(
        {
            "project_id": project_id,
            "created": created,
            "skipped_existing": skipped_existing,
            "skipped_unsupported": unsupported,
            "failed": failed,
            "project_memory_version": refreshed.get("project_memory_version"),
        }
    )
    return 0 if not failed else 2


def cmd_context_extract_session(ctx: Context, args: argparse.Namespace) -> int:
    data = api_request_v2(ctx, "POST", f"/sessions/{args.session_id}/knowledge/extract")
    if args.pull and isinstance(data, dict):
        project_id = getattr(args, "project_id", None) or ctx.project_id or data.get("project_id")
        if not project_id:
            raise ArcaneForgeError("Extraction completed, but --pull requires --project-id or ARCANE_FORGE_PROJECT_ID")
        pull_args = argparse.Namespace(project_id=project_id, limit=args.limit, replace=False)
        cmd_context_pull(ctx, pull_args)
    else:
        print_json(data)
    return 0


def cmd_context_session_get(ctx: Context, args: argparse.Namespace) -> int:
    print_json(api_request_v2(ctx, "GET", f"/sessions/{args.session_id}/context"))
    return 0


def cmd_context_session_update(ctx: Context, args: argparse.Namespace) -> int:
    if args.value_json is not None:
        value = read_json_arg(args.value_json, default=None)
    elif args.value is not None:
        value = args.value
    else:
        raise ArcaneForgeError("Provide --value-json or --value")
    print_json(api_request_v2(ctx, "PATCH", f"/sessions/{args.session_id}/context", {"key": args.key, "value": value}))
    return 0


def cmd_context_session_close_question(ctx: Context, args: argparse.Namespace) -> int:
    print_json(
        api_request_v2(
            ctx,
            "PATCH",
            f"/sessions/{args.session_id}/context",
            {"key": "open_questions_remove", "value": {"question": args.question}},
        )
    )
    return 0


def cmd_context_session_pull(ctx: Context, args: argparse.Namespace) -> int:
    project_id = getattr(args, "project_id", None) or ctx.project_id
    data = api_request_v2(ctx, "GET", f"/sessions/{args.session_id}/context")
    if not isinstance(data, dict):
        raise ArcaneForgeError("Unexpected session context response")
    existing = load_project_context(ctx.workspace, project_id)
    incoming = session_context_to_project_context(str(project_id) if project_id else None, data)
    merged = merge_project_context(existing, incoming, replace=args.replace)
    save_project_context(ctx.workspace, merged)
    print_json(
        {
            "session_id": args.session_id,
            "project_id": merged.get("project_id"),
            "context_path": str(project_context_path(ctx.workspace)),
            "design_memory_path": str(design_memory_path(ctx.workspace)),
            "counts": {
                "established_facts": len(merged.get("established_facts") or []),
                "design_decisions": len(merged.get("design_decisions") or []),
                "user_preferences": len(merged.get("user_preferences") or []),
                "open_questions": len(merged.get("open_questions") or []),
            },
        }
    )
    return 0


def cmd_context_diff(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    local = load_project_context(ctx.workspace, project_id)
    remote = fetch_remote_project_context(ctx, project_id, limit=args.limit)
    diff = summarize_project_context_diff(local, remote["items"])
    print_json(
        {
            "project_id": project_id,
            "project_memory_version": remote.get("project_memory_version"),
            "counts": {
                "in_both": len(diff["in_both"]),
                "local_only": len(diff["local_only"]),
                "remote_only": len(diff["remote_only"]),
                "local_only_open_questions": len(diff["local_only_open_questions"]),
            },
            "diff": diff,
        }
    )
    return 0


def cmd_context_apply_plan(ctx: Context, args: argparse.Namespace) -> int:
    project_id = require_project_id(ctx, args)
    plan = read_context_input(ctx.workspace, args)
    operations = plan.get("operations") or plan.get("ops") or []
    if not isinstance(operations, list):
        raise ArcaneForgeError("Reconcile plan must contain an operations list")
    normalized_ops = [op for op in operations if isinstance(op, dict)]
    delete_ops = [op for op in normalized_ops if str(op.get("op") or op.get("action") or "").lower() == "delete"]
    if delete_ops and not args.allow_delete and not args.dry_run:
        raise ArcaneForgeError("Plan contains delete operations; rerun with --allow-delete after review")

    if args.dry_run:
        print_json(
            {
                "project_id": project_id,
                "dry_run": True,
                "operations": normalized_ops,
                "delete_requires_allow_delete": bool(delete_ops),
            }
        )
        return 0

    applied: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for op in normalized_ops:
        action = str(op.get("op") or op.get("action") or "").lower()
        try:
            if action == "create":
                body = {"type": op["type"], "content": op["content"]}
                if op.get("original_text"):
                    body["original_text"] = op["original_text"]
                result = api_request_v2(ctx, "POST", f"/projects/{project_id}/project-context", body)
            elif action == "update":
                entry_id = str(op.get("entry_id") or op.get("id") or "")
                if not entry_id:
                    raise ArcaneForgeError("update operation requires entry_id")
                body = {key: op[key] for key in ("type", "content", "version") if key in op and op[key] is not None}
                if not body:
                    raise ArcaneForgeError("update operation requires type, content, or version")
                result = api_request_v2(ctx, "PATCH", f"/projects/{project_id}/project-context/{entry_id}", body)
            elif action == "delete":
                entry_id = str(op.get("entry_id") or op.get("id") or "")
                if not entry_id:
                    raise ArcaneForgeError("delete operation requires entry_id")
                result = api_request_v2(ctx, "DELETE", f"/projects/{project_id}/project-context/{entry_id}")
            else:
                raise ArcaneForgeError(f"Unsupported operation: {action}")
            applied.append({"operation": op, "result": result})
        except Exception as exc:
            failed.append({"operation": op, "error": str(exc)})

    local_refreshed = False
    project_memory_version = None
    if not args.no_local_refresh:
        refreshed = fetch_remote_project_context(ctx, project_id, limit=args.limit)
        project_memory_version = refreshed.get("project_memory_version")
        existing = load_project_context(ctx.workspace, project_id)
        final_context = remote_entries_to_project_context(project_id, refreshed["items"])
        final_context["open_questions"] = list(existing.get("open_questions") or [])
        final_context["agent_decisions"] = list(existing.get("agent_decisions") or [])
        if existing.get("active_document_path") and not final_context.get("active_document_path"):
            final_context["active_document_path"] = existing["active_document_path"]
        local_context = plan.get("local_context")
        if isinstance(local_context, dict):
            if plan.get("replace_local_context"):
                final_context = merge_project_context(final_context, local_context, replace=True)
            else:
                final_context = merge_project_context(final_context, local_context)
        save_project_context(ctx.workspace, final_context)
        local_hash = hash_file(project_context_path(ctx.workspace))
        manifest = load_sync_manifest(ctx.workspace, project_id)
        update_context_manifest(
            ctx.workspace,
            manifest,
            remote_entries=refreshed["items"],
            project_memory_version=project_memory_version,
            local_hash=local_hash,
            last_pulled=True,
            last_uploaded=bool(applied),
        )
        local_refreshed = True

    print_json(
        {
            "project_id": project_id,
            "applied": applied,
            "failed": failed,
            "local_refreshed": local_refreshed,
            "project_memory_version": project_memory_version,
            "context_path": str(project_context_path(ctx.workspace)),
            "design_memory_path": str(design_memory_path(ctx.workspace)),
        }
    )
    return 0 if not failed else 2


def manifest_path(workspace: Path) -> Path:
    return workspace / "docs" / "asset_manifest.json"


def load_manifest(workspace: Path) -> dict[str, Any]:
    path = manifest_path(workspace)
    if not path.exists():
        return {"version": 1, "assets": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(workspace: Path, manifest: dict[str, Any]) -> None:
    path = manifest_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def update_manifest_asset(workspace: Path, asset_id: str, updates: dict[str, Any]) -> None:
    manifest = load_manifest(workspace)
    assets = manifest.setdefault("assets", [])
    for asset in assets:
        if asset.get("id") == asset_id:
            asset.update(updates)
            save_manifest(workspace, manifest)
            return
    assets.append({"id": asset_id, **updates})
    save_manifest(workspace, manifest)


def add_extracted_assets_to_manifest(workspace: Path, kind: str, extraction: dict[str, Any]) -> None:
    manifest = load_manifest(workspace)
    assets = manifest.setdefault("assets", [])
    existing_ids = {asset.get("id") for asset in assets}
    for index, item in enumerate(extraction.get("assets") or []):
        base_id = str(item.get("id") or item.get("name") or f"{kind}_{index}").lower()
        normalized = "".join(ch if ch.isalnum() else "_" for ch in base_id).strip("_") or f"{kind}_{index}"
        candidate = normalized
        suffix = 2
        while candidate in existing_ids:
            candidate = f"{normalized}_{suffix}"
            suffix += 1
        existing_ids.add(candidate)
        assets.append(
            {
                "id": candidate,
                "kind": kind,
                "name": item.get("name") or candidate,
                "description": item.get("description") or "",
                "prompt": item.get("prompt") or "",
                "tags": item.get("tags") or [],
                "backend_asset_id": None,
                "backend_generation_id": None,
                "status": "planned",
                "local_path": None,
                "integration_status": "not_started",
                "requirements": item.get("metadata") or {},
                "notes": "Extracted from docs by Arcane Forge backend.",
            }
        )
    save_manifest(workspace, manifest)


def add_common_asset_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project-id")


def add_kind_commands(subparsers: argparse._SubParsersAction[argparse.ArgumentParser], kind: str) -> None:
    kind_parser = subparsers.add_parser(kind)
    kind_sub = kind_parser.add_subparsers(dest="kind_command", required=True)

    create = kind_sub.add_parser("create-asset")
    add_common_asset_args(create)
    create.add_argument("--name", required=True)
    create.add_argument("--description", default="")
    create.add_argument("--tag", action="append", default=[])
    create.add_argument("--metadata-json")
    create.set_defaults(func=lambda ctx, args, k=kind: cmd_asset_create(ctx, args, k))

    generate = kind_sub.add_parser("generate")
    generate.add_argument("--asset-id", required=True)
    generate.add_argument("--prompt", required=True)
    if kind == "image":
        generate.add_argument("--model", default="gpt-image-1")
        generate.add_argument("--config-json")
        generate.add_argument(
            "--count",
            type=int,
            default=3,
            help="Number of image candidates to create; defaults to 3 for quality selection",
        )
    elif kind == "sfx":
        generate.add_argument("--model", default="elevenlabs")
        generate.add_argument("--negative-prompt")
        generate.add_argument("--duration-seconds", type=float)
        generate.add_argument("--prompt-influence", type=float)
        generate.add_argument("--count", type=int, default=1)
    else:
        generate.add_argument("--music-length-ms", type=int, required=True)
        generate.add_argument("--count", type=int, default=1)
    generate.set_defaults(func=lambda ctx, args, k=kind: cmd_asset_generate(ctx, args, k))

    poll = kind_sub.add_parser("poll")
    poll.add_argument("--generation-id", required=True)
    poll.add_argument("--interval", type=float, default=5.0)
    poll.add_argument("--timeout", type=int, default=600)
    poll.set_defaults(func=lambda ctx, args, k=kind: cmd_asset_poll(ctx, args, k))

    favorite = kind_sub.add_parser("favorite")
    favorite.add_argument("--generation-id", required=True)
    favorite.add_argument("--asset-id")
    favorite.set_defaults(func=lambda ctx, args, k=kind: cmd_asset_favorite(ctx, args, k))

    download = kind_sub.add_parser("download")
    download.add_argument("--generation-id", required=True)
    download.add_argument("--output")
    download.add_argument("--manifest-id")
    download.add_argument("--timeout", type=int, default=120)
    download.set_defaults(func=lambda ctx, args, k=kind: cmd_asset_download(ctx, args, k))

    prompt = kind_sub.add_parser("generate-prompt")
    add_common_asset_args(prompt)
    prompt.add_argument("--asset-info-json", required=True)
    prompt.add_argument("--generator-info-json", required=True)
    prompt.set_defaults(func=lambda ctx, args, k=kind: cmd_generate_prompt(ctx, args, k))

    if kind == "image":
        upload = kind_sub.add_parser("upload")
        mode = upload.add_mutually_exclusive_group(required=True)
        mode.add_argument("--asset-id")
        mode.add_argument("--name")
        mode.add_argument("--generation-id")
        upload.add_argument("--project-id")
        upload.add_argument("--file", required=True)
        upload.add_argument("--description", default="")
        upload.add_argument("--tag", action="append", default=[])
        upload.add_argument("--origin", choices=sorted(IMAGE_ORIGINS), default="external_generated")
        upload.add_argument("--provider")
        upload.add_argument("--model")
        prompt_group = upload.add_mutually_exclusive_group()
        prompt_group.add_argument("--prompt")
        prompt_group.add_argument("--prompt-file")
        upload.add_argument("--source-timestamp")
        upload.add_argument("--metadata-json")
        upload.add_argument("--config-json")
        upload.add_argument("--asset-manifest-id")
        upload.set_defaults(func=cmd_image_upload)

        upload_manifest = kind_sub.add_parser("upload-manifest")
        upload_manifest.add_argument("--input", required=True)
        upload_manifest.add_argument("--project-id")
        upload_manifest.add_argument("--dry-run", action="store_true")
        upload_manifest.add_argument("--resume-from")
        upload_manifest.add_argument("--result-ledger")
        upload_manifest.set_defaults(func=cmd_image_upload_manifest)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Arcane Forge portable agent CLI")
    parser.add_argument("--workspace", default=os.getcwd(), help="Game workspace path")
    parser.add_argument("--env-file", help="Optional env file; defaults to <workspace>/.arcane-forge/agent.env")
    subparsers = parser.add_subparsers(dest="command", required=True)

    config = subparsers.add_parser("config")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_init = config_sub.add_parser("init")
    config_init.add_argument("--workspace", default=argparse.SUPPRESS, help="Game workspace path")
    config_init.add_argument("--credentials-file", action="store_true", help="Create a blank ignored credential file for the user to edit locally")
    config_init.set_defaults(func=cmd_config_init)
    config_status = config_sub.add_parser("status", help="Non-chargeable redacted configuration check")
    config_status.set_defaults(func=cmd_config_status)

    auth = subparsers.add_parser("auth")
    auth_sub = auth.add_subparsers(dest="auth_command", required=True)
    login = auth_sub.add_parser("login")
    login.add_argument("--email")
    login.add_argument("--password-stdin", action="store_true")
    login.set_defaults(func=cmd_auth_login)
    refresh = auth_sub.add_parser("refresh")
    refresh.set_defaults(func=cmd_auth_refresh)
    status_parser = auth_sub.add_parser("status")
    status_parser.set_defaults(func=cmd_auth_status)

    project = subparsers.add_parser("project")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    project_list = project_sub.add_parser("list")
    project_list.set_defaults(func=cmd_project_list)
    project_create = project_sub.add_parser("create")
    project_create.add_argument("--name", required=True)
    project_create.add_argument("--description", required=True)
    project_create.set_defaults(func=cmd_project_create)
    project_ensure = project_sub.add_parser("ensure")
    project_ensure.add_argument("--name", required=True)
    project_ensure.add_argument("--description", required=True)
    project_ensure.set_defaults(func=cmd_project_ensure)

    for kind in ("image", "sfx", "music"):
        add_kind_commands(subparsers, kind)

    assets = subparsers.add_parser("assets")
    assets_sub = assets.add_subparsers(dest="assets_command", required=True)
    extract = assets_sub.add_parser("extract")
    extract.add_argument("--kind", required=True, choices=["image", "sfx"])
    extract.add_argument("--project-id")
    extract.add_argument("--docs-dir", default="docs")
    extract.add_argument("--write-manifest", action="store_true")
    extract.set_defaults(func=cmd_assets_extract)

    comments = subparsers.add_parser("comments")
    comments_sub = comments.add_subparsers(dest="comments_command", required=True)
    comments_list = comments_sub.add_parser("list")
    comments_list.add_argument("--project-id")
    comments_list.add_argument("--resource-type", required=True, choices=sorted(COMMENT_RESOURCE_TYPES))
    comments_list.add_argument("--resource-id")
    comments_list.add_argument("--limit", type=int, default=50)
    comments_list.add_argument("--offset", type=int, default=0)
    comments_list.set_defaults(func=cmd_comments_list)
    comments_add = comments_sub.add_parser("add")
    comments_add.add_argument("--project-id")
    comments_add.add_argument("--resource-type", required=True, choices=sorted(COMMENT_RESOURCE_TYPES))
    comments_add.add_argument("--resource-id")
    add_body = comments_add.add_mutually_exclusive_group(required=True)
    add_body.add_argument("--body")
    add_body.add_argument("--body-file")
    comments_add.set_defaults(func=cmd_comments_add)
    comments_edit = comments_sub.add_parser("edit")
    comments_edit.add_argument("--project-id")
    comments_edit.add_argument("--comment-id", required=True, type=int)
    edit_body = comments_edit.add_mutually_exclusive_group(required=True)
    edit_body.add_argument("--body")
    edit_body.add_argument("--body-file")
    comments_edit.set_defaults(func=cmd_comments_edit)
    comments_delete = comments_sub.add_parser("delete")
    comments_delete.add_argument("--project-id")
    comments_delete.add_argument("--comment-id", required=True, type=int)
    comments_delete.set_defaults(func=cmd_comments_delete)

    docs = subparsers.add_parser("docs")
    docs_sub = docs.add_subparsers(dest="docs_command", required=True)
    docs_status = docs_sub.add_parser("status")
    docs_status.add_argument("--project-id")
    docs_status.set_defaults(func=cmd_docs_status)
    docs_pull = docs_sub.add_parser("pull")
    docs_pull.add_argument("--project-id")
    docs_pull.add_argument("--path", action="append", default=[])
    docs_pull.add_argument("--force", action="store_true")
    docs_pull.set_defaults(func=cmd_docs_pull)
    docs_push = docs_sub.add_parser("push")
    docs_push.add_argument("--project-id")
    docs_push.add_argument("--path", action="append", default=[])
    docs_push.add_argument("--force", action="store_true")
    docs_push.add_argument("--comment")
    docs_push.set_defaults(func=cmd_docs_push)

    context = subparsers.add_parser("context")
    context_sub = context.add_subparsers(dest="context_command", required=True)
    context_status = context_sub.add_parser("status")
    context_status.add_argument("--project-id")
    context_status.add_argument("--remote", action="store_true")
    context_status.add_argument("--limit", type=int, default=200)
    context_status.set_defaults(func=cmd_context_status)
    context_export = context_sub.add_parser("export")
    context_export.add_argument("--project-id")
    context_export.add_argument("--output")
    context_export.set_defaults(func=cmd_context_export)
    context_import = context_sub.add_parser("import")
    context_import.add_argument("--project-id")
    context_import.add_argument("--input")
    context_import.add_argument("--json")
    context_import.add_argument("--replace", action="store_true")
    context_import.set_defaults(func=cmd_context_import)
    context_list = context_sub.add_parser("list")
    context_list.add_argument("--project-id")
    context_list.add_argument("--type")
    context_list.add_argument("--query")
    context_list.add_argument("--limit", type=int, default=200)
    context_list.set_defaults(func=cmd_context_list)
    context_create = context_sub.add_parser("create")
    context_create.add_argument("--project-id")
    context_create.add_argument("--type", required=True, choices=sorted(set(LOCAL_BUCKET_TO_REMOTE_TYPE.values())))
    context_create.add_argument("--content", required=True)
    context_create.add_argument("--original-text")
    context_create.set_defaults(func=cmd_context_create)
    context_update = context_sub.add_parser("update")
    context_update.add_argument("--project-id")
    context_update.add_argument("--entry-id", required=True)
    context_update.add_argument("--type", choices=sorted(set(LOCAL_BUCKET_TO_REMOTE_TYPE.values())))
    context_update.add_argument("--content")
    context_update.add_argument("--version", type=int)
    context_update.set_defaults(func=cmd_context_update)
    context_delete = context_sub.add_parser("delete")
    context_delete.add_argument("--project-id")
    context_delete.add_argument("--entry-id", required=True)
    context_delete.set_defaults(func=cmd_context_delete)
    context_pull = context_sub.add_parser("pull")
    context_pull.add_argument("--project-id")
    context_pull.add_argument("--limit", type=int, default=200)
    context_pull.add_argument("--replace", action="store_true")
    context_pull.set_defaults(func=cmd_context_pull)
    context_push = context_sub.add_parser("push")
    context_push.add_argument("--project-id")
    context_push.add_argument("--limit", type=int, default=200)
    context_push.set_defaults(func=cmd_context_push)
    context_diff = context_sub.add_parser("diff")
    context_diff.add_argument("--project-id")
    context_diff.add_argument("--limit", type=int, default=200)
    context_diff.set_defaults(func=cmd_context_diff)
    context_apply = context_sub.add_parser("apply-plan")
    context_apply.add_argument("--project-id")
    context_apply.add_argument("--input")
    context_apply.add_argument("--json")
    context_apply.add_argument("--allow-delete", action="store_true")
    context_apply.add_argument("--dry-run", action="store_true")
    context_apply.add_argument("--no-local-refresh", action="store_true")
    context_apply.add_argument("--limit", type=int, default=200)
    context_apply.set_defaults(func=cmd_context_apply_plan)
    context_extract = context_sub.add_parser("extract-session")
    context_extract.add_argument("--session-id", required=True)
    context_extract.add_argument("--project-id")
    context_extract.add_argument("--pull", action="store_true")
    context_extract.add_argument("--limit", type=int, default=200)
    context_extract.set_defaults(func=cmd_context_extract_session)
    context_session_get = context_sub.add_parser("session-get")
    context_session_get.add_argument("--session-id", required=True)
    context_session_get.set_defaults(func=cmd_context_session_get)
    context_session_update = context_sub.add_parser("session-update")
    context_session_update.add_argument("--session-id", required=True)
    context_session_update.add_argument("--key", required=True)
    context_session_update.add_argument("--value")
    context_session_update.add_argument("--value-json")
    context_session_update.set_defaults(func=cmd_context_session_update)
    context_session_close = context_sub.add_parser("session-close-question")
    context_session_close.add_argument("--session-id", required=True)
    context_session_close.add_argument("--question", required=True)
    context_session_close.set_defaults(func=cmd_context_session_close_question)
    context_session_pull = context_sub.add_parser("session-pull")
    context_session_pull.add_argument("--session-id", required=True)
    context_session_pull.add_argument("--project-id")
    context_session_pull.add_argument("--replace", action="store_true")
    context_session_pull.set_defaults(func=cmd_context_session_pull)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        ctx = load_context(args)
        return int(args.func(ctx, args) or 0)
    except ArcaneForgeError as exc:
        print(f"arcane_forge: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
