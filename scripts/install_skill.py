#!/usr/bin/env python3
"""Install a complete local skill without caches, credentials, or destructive merges."""
from __future__ import annotations

import argparse
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path


IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.py[cod]", ".DS_Store", ".git", ".venv", "venv", "env",
    "node_modules", ".cache", ".pytest_cache", ".env", ".env.*", "*.env",
    ".arcane-forge", "test_result", "*.log", "*.tar.gz", "*.tgz", "*.zip",
)


def validate_source(directory: Path) -> None:
    for name in ("SKILL.md", "scripts/arcane_forge.py", "scripts/analyze_video.py",
                 "scripts/render_docs.py", "scripts/video_analysis/config.py",
                 "scripts/video-requirements.txt", "references/backend-api.md",
                 "assets/browser-test-harness/package.json"):
        if not (directory / name).is_file():
            raise ValueError(f"Incomplete skill: missing {name}")
    for root in directory.rglob("*"):
        if root.is_symlink():
            raise ValueError("Skill source contains a symlink; use regular packaged files")


def install(source: Path, destination: Path, *, replace: bool = False) -> Path | None:
    source = source.expanduser().resolve()
    # Check the leaf before resolving so an installed symlink is never replaced.
    destination = destination.expanduser().absolute()
    if destination.is_symlink():
        raise ValueError("Destination is a symlink; select a regular skill directory")
    destination = destination.resolve()
    if destination == source or source.is_relative_to(destination) or destination.is_relative_to(source):
        raise ValueError("Source and destination must be separate directories")
    validate_source(source)
    if destination.exists():
        if not destination.is_dir() or not (destination / "SKILL.md").is_file():
            raise ValueError("Destination exists but is not a skill; refusing to replace it")
        if not replace:
            raise ValueError("Skill already exists; inspect it and use reinstall-skill to back it up and replace it")
    destination.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix=".skill-install-", dir=destination.parent) as temporary:
        staged = Path(temporary) / source.name
        shutil.copytree(source, staged, ignore=IGNORE)
        validate_source(staged)
        if destination.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            # Keep backups outside the host's scanned skills directory.
            backup = destination.parent.parent / "skill-backups" / f"{destination.name}-{stamp}"
            backup.parent.mkdir(parents=True, exist_ok=True)
            destination.rename(backup)
        try:
            staged.rename(destination)
        except OSError:
            if backup:
                backup.rename(destination)
            raise
    return backup


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    try:
        backup = install(args.source, args.destination, replace=args.replace)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Installation failed: {exc}\n")
    print(f"Installed: {args.destination.expanduser().resolve()}")
    if backup:
        print(f"Previous skill preserved: {backup}")


if __name__ == "__main__":
    main()
