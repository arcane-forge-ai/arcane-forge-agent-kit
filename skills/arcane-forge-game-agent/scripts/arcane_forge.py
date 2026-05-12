#!/usr/bin/env python3
"""Portable Arcane Forge agent CLI.

Stdlib-only helper for agent workflows: config, auth, projects, image/SFX/music
assets, generation polling, downloads, prompt generation, and asset extraction.
"""

from __future__ import annotations

import argparse
import getpass
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_API_BASE_URL = "https://arcane-forge-service.dev.arcaneforge.ai/"
TERMINAL_SUCCESS = {"completed"}
TERMINAL_FAILURE = {"failed", "cancelled"}
RUNNING_STATES = {"pending", "queued", "generating"}


class ArcaneForgeError(RuntimeError):
    pass


@dataclass
class Context:
    workspace: Path
    env: dict[str, str]
    auth_path: Path

    @property
    def api_base_url(self) -> str:
        return self.env.get("ARCANE_FORGE_API_BASE_URL", DEFAULT_API_BASE_URL).rstrip("/")

    @property
    def api_v1_url(self) -> str:
        return f"{self.api_base_url}/api/v1"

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
    env = dict(os.environ)
    env.update(parse_env_file(env_path))
    return Context(workspace=workspace, env=env, auth_path=config_dir / "auth.json")


def ensure_config_dir(ctx: Context) -> Path:
    path = ctx.workspace / ".arcane-forge"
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


def load_auth(ctx: Context) -> dict[str, Any]:
    if not ctx.auth_path.exists():
        return {}
    return json.loads(ctx.auth_path.read_text(encoding="utf-8"))


def save_auth(ctx: Context, data: dict[str, Any]) -> None:
    ensure_config_dir(ctx)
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


def cmd_config_init(ctx: Context, _args: argparse.Namespace) -> int:
    config_dir = ensure_config_dir(ctx)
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
                    "",
                ]
            ),
            encoding="utf-8",
        )
    print_json({"workspace": str(ctx.workspace), "example": str(example_path)})
    return 0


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
    if not root.exists():
        raise ArcaneForgeError(f"Docs directory does not exist: {root}")
    chunks: list[str] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".txt"}:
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Arcane Forge portable agent CLI")
    parser.add_argument("--workspace", default=os.getcwd(), help="Game workspace path")
    parser.add_argument("--env-file", help="Optional env file; defaults to <workspace>/.arcane-forge/agent.env")
    subparsers = parser.add_subparsers(dest="command", required=True)

    config = subparsers.add_parser("config")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_init = config_sub.add_parser("init")
    config_init.add_argument("--workspace", default=argparse.SUPPRESS, help="Game workspace path")
    config_init.set_defaults(func=cmd_config_init)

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

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ctx = load_context(args)
    try:
        return int(args.func(ctx, args) or 0)
    except ArcaneForgeError as exc:
        print(f"arcane_forge: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
