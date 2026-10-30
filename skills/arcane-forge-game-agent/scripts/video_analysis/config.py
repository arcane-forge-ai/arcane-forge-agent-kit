"""Non-chargeable configuration checks. This module intentionally uses only stdlib."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_MODEL = "doubao-seed-2-0-pro-260215"
DEFAULT_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"


class ConfigurationError(RuntimeError):
    pass


def parse_env(path: Path, *, required: bool = False) -> dict[str, str]:
    if not path.exists():
        if required:
            raise ConfigurationError("The selected credential file does not exist")
        return {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise ConfigurationError("The selected credential file cannot be read") from exc
    result = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip("\"'")
    return result


def workspace_path(value: str | Path | None, *, must_exist: bool = True) -> Path:
    if value is None or not str(value).strip():
        raise ConfigurationError("Ask the user to select a game workspace first")
    path = Path(value).expanduser().resolve()
    if must_exist and not path.is_dir():
        raise ConfigurationError("The selected workspace does not exist or is not a directory")
    if path.exists() and not path.is_dir():
        raise ConfigurationError("The selected workspace is not a directory")
    return path


def inside_workspace(workspace: Path, path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(workspace.resolve()):
        raise ConfigurationError("Output or configuration directory escapes the selected workspace")
    return resolved


@dataclass(frozen=True)
class VideoConfig:
    workspace: Path
    api_key: str = field(repr=False)
    key_source: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL

    def public_status(self) -> dict:
        return {
            "status": "configured" if self.api_key else "needs_configuration",
            "provider": "doubao",
            "credential_configured": bool(self.api_key),
            "credential_source": self.key_source,
            "model": self.model,
            "base_url": self.base_url,
            "workspace": str(self.workspace),
            "dependencies": {name: bool(shutil.which(name)) for name in ("ffmpeg", "ffprobe")},
            "live_provider_checked": False,
        }


def load_config(workspace: str | Path, env_file: str | Path | None = None,
                *, environ: dict[str, str] | None = None) -> VideoConfig:
    root = workspace_path(workspace)
    env = dict(os.environ if environ is None else environ)
    path = Path(env_file).expanduser().resolve() if env_file else root / ".arcane-forge" / "agent.env"
    values = parse_env(path, required=env_file is not None)
    # Source precedence applies BEFORE aliases: a file's DOUBAO_API_KEY beats an inherited ARK_API_KEY.
    key, source = "", "missing"
    for data, label in ((values, "selected_env_file" if env_file else "workspace_env_file"), (env, "environment")):
        for alias in ("ARK_API_KEY", "DOUBAO_API_KEY"):
            if data.get(alias, "").strip():
                key, source = data[alias].strip(), label
                break
        if key:
            break
    settings = {**env, **{k: v for k, v in values.items() if v}}
    base = settings.get("DOUBAO_ARK_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigurationError("Doubao base URL must be an explicitly configured HTTPS API URL without credentials/query")
    model = settings.get("DOUBAO_VIDEO_MODEL", DEFAULT_MODEL)
    if not model.startswith("doubao-seed-") or "-pro-" not in model:
        raise ConfigurationError("Video understanding requires an explicitly configured Doubao Seed Pro model; no fallback")
    return VideoConfig(root, key, source, base, model)
