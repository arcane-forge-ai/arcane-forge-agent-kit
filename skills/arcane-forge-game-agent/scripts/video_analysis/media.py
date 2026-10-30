from __future__ import annotations

import base64
import hashlib
import ipaddress
import math
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from .artifacts import atomic_json, read_json

DERIVATIVE_FPS = 10
MAX_DATA_URL_BYTES = 8 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 250 * 1024 * 1024
MEDIA_VERSION = "silent-640w-10fps-150k.v3"


class MediaError(RuntimeError):
    pass


@dataclass(frozen=True)
class Segment:
    path: Path
    start_seconds: float
    source_duration_seconds: float
    uploaded_duration_seconds: float


@dataclass(frozen=True)
class PreparedVideo:
    original_path: Path
    segments: tuple[Segment, ...]
    duration_seconds: float
    sha256: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_public_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise MediaError("Only publicly accessible HTTP(S) video URLs without credentials are supported")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except (socket.gaierror, ValueError) as exc:
        raise MediaError("Media hostname could not be resolved") from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise MediaError("Private, local, reserved, and non-public media hosts are rejected")


def provenance_url(url: str) -> str:
    """Keep the source locator without persisting possible signed/query credentials."""
    parts = urlsplit(url)
    query = urlencode([(name, "[REDACTED]") for name, _ in parse_qsl(parts.query, keep_blank_values=True)])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def download_public_video(url: str, destination: Path, *, client=None, max_bytes=MAX_DOWNLOAD_BYTES) -> Path:
    if destination.exists():
        raise MediaError("Download destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    owns = client is None
    created = False
    client = client or httpx.Client(timeout=60, follow_redirects=False)
    try:
        current = url
        for _ in range(6):
            # Validate BEFORE every request, including redirects, not after contacting a private host.
            ensure_public_url(current)
            with client.stream("GET", current, follow_redirects=False) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    current = urljoin(current, response.headers.get("location", ""))
                    continue
                response.raise_for_status()
                kind = response.headers.get("content-type", "").lower()
                if kind and "video" not in kind and "octet-stream" not in kind:
                    raise MediaError("URL is not a directly downloadable video; request a local clip")
                total = 0
                with destination.open("xb") as stream:
                    created = True
                    for chunk in response.iter_bytes(1024 * 1024):
                        total += len(chunk)
                        if total > max_bytes:
                            raise MediaError("Video exceeds download size limit")
                        stream.write(chunk)
                return destination
        raise MediaError("Too many video redirects")
    except Exception as exc:
        if created:
            destination.unlink(missing_ok=True)
        if isinstance(exc, httpx.HTTPError):
            raise MediaError("Public video could not be downloaded; request a local clip") from exc
        raise
    finally:
        if owns:
            client.close()


def probe_duration(path: Path) -> float:
    try:
        result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)], capture_output=True, text=True, timeout=60)
        duration = float(result.stdout.strip()) if result.returncode == 0 else 0
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise MediaError("ffprobe could not read video duration; check dependency and media") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise MediaError("Video duration must be finite and positive")
    return duration


def compress(source: Path, destination: Path, *, start=0.0, duration=None) -> None:
    if destination.is_symlink():
        raise MediaError("Refusing a symlinked derivative destination")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.6f}", "-i", str(source)]
    if duration is not None:
        command += ["-t", f"{duration:.6f}"]
    # Output -r alone can duplicate trailing frames and add 200ms to a short clip.
    command += ["-vf", f"scale=640:-2,fps={DERIVATIVE_FPS}", "-b:v", "150k", "-an", str(destination)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MediaError("Video preparation failed; check ffmpeg and source media") from exc
    if result.returncode:
        raise MediaError("ffmpeg could not prepare the video")


def data_url_size(path: Path) -> int:
    return len("data:video/mp4;base64,") + 4 * math.ceil(path.stat().st_size / 3)


def as_data_url(path: Path) -> str:
    return "data:video/mp4;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def prepare_video(source: Path, directory: Path, max_data_url_bytes=MAX_DATA_URL_BYTES) -> PreparedVideo:
    source = source.resolve()
    if not source.is_file():
        raise MediaError("Selected video file does not exist")
    source_hash, duration = sha256_file(source), probe_duration(source)
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "prepared.json"
    old = read_json(manifest, {})
    if old.get("source_sha256") == source_hash and old.get("media_version") == MEDIA_VERSION and old.get("max_data_url_bytes") == max_data_url_bytes:
        segments = []
        for row in old["segments"]:
            path = directory / row["file"]
            if path.parent.resolve() != directory.resolve() or path.is_symlink() or not path.is_file() or sha256_file(path) != row["sha256"]:
                break
            segments.append(Segment(path, row["start_seconds"], row["source_duration_seconds"], row["uploaded_duration_seconds"]))
        if segments and len(segments) == len(old["segments"]):
            return PreparedVideo(source, tuple(segments), duration, source_hash)
    full = directory / "full.mp4"
    compress(source, full)
    if data_url_size(full) <= max_data_url_bytes:
        segments = [Segment(full, 0, duration, probe_duration(full))]
    else:
        initial = max(2, math.ceil(data_url_size(full) / max_data_url_bytes))
        segments = []
        for count in range(initial, 65):
            current = []
            for index in range(count):
                start, end = index * duration / count, (index + 1) * duration / count
                path = directory / f"chunk-{count}-{index + 1:03}.mp4"
                compress(source, path, start=start, duration=end - start)
                current.append(Segment(path, start, end - start, probe_duration(path)))
            if all(data_url_size(segment.path) <= max_data_url_bytes for segment in current):
                segments = current
                break
            for segment in current:
                segment.path.unlink()
        if not segments:
            raise MediaError("Clip could not fit native-video payload limits; request a shorter clip")
        full.unlink()
    if any(abs(s.uploaded_duration_seconds - s.source_duration_seconds) > 1.5 / DERIVATIVE_FPS + .001 for s in segments):
        raise MediaError("Derivative/source timebase drift is too large; no video request was sent")
    atomic_json(manifest, {"source_sha256": source_hash, "source_duration_seconds": duration, "media_version": MEDIA_VERSION,
                          "max_data_url_bytes": max_data_url_bytes, "segments": [
                              {"file": s.path.name, "sha256": sha256_file(s.path), "start_seconds": s.start_seconds,
                               "source_duration_seconds": s.source_duration_seconds, "uploaded_duration_seconds": s.uploaded_duration_seconds}
                              for s in segments]})
    return PreparedVideo(source, tuple(segments), duration, source_hash)
