from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path


class PendingRequest(RuntimeError):
    """An interrupted chargeable operation needs reconciliation, not an automatic retry."""


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"data:(?:video|image)/[^;,\s]+;base64,[A-Za-z0-9+/=]+", "[MEDIA OMITTED]", text, flags=re.I)
    text = re.sub(r"Bearer\s+[^\s\"'<>]+", "Bearer [REDACTED]", text, flags=re.I)
    text = re.sub(r'((?:api[_-]?key|access_token|refresh_token|authorization)[\"\s]*[:=]\s*[\"]?)[^\"\s,}]+',
                  r'\1[REDACTED]', text, flags=re.I)
    return text


def atomic_text(path: Path, value: str, *, secrets: tuple[str, ...] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(redact(value, secrets))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_json(path: Path, value: object, *, secrets: tuple[str, ...] = ()) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", secrets=secrets)


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@contextmanager
def operation_lock(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / ".operation.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise PendingRequest("Operation is locked. Check the prior process and request journal before removing a stale lock") from exc
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump({"pid": os.getpid()}, stream)
        yield
    finally:
        lock.unlink(missing_ok=True)
