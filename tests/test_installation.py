"""Exercise the public installation path without changing the user's installed skill."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("install_skill", ROOT / "scripts/install_skill.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def test_make_install_is_complete_relocatable_and_offline(tmp_path):
    destination_root = tmp_path / "agent with spaces" / "skills"
    env = {key: value for key, value in os.environ.items() if key not in {"CODEX_HOME", "PYTHONPATH"}}
    result = subprocess.run(
        ["make", "install-skill", f"SKILLS_DIR={destination_root}", f"PYTHON={sys.executable}"],
        cwd=ROOT, env=env, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    destination = destination_root / "arcane-forge-game-agent"
    source = ROOT / "skills/arcane-forge-game-agent"
    source_files = {path.relative_to(source) for path in source.rglob("*")
                    if path.is_file() and "__pycache__" not in path.parts
                    and path.suffix != ".pyc" and path.name != ".DS_Store"}
    assert source_files == {path.relative_to(destination) for path in destination.rglob("*") if path.is_file()}
    game = tmp_path / "selected game"
    game.mkdir()
    for helper in ("arcane_forge.py", "analyze_video.py", "render_docs.py"):
        check = subprocess.run([sys.executable, "-S", str(destination / "scripts" / helper), "--help"],
                               cwd=tmp_path, env=env, text=True, capture_output=True)
        assert check.returncode == 0, check.stderr
    initialized = subprocess.run(
        [sys.executable, "-S", str(destination / "scripts/arcane_forge.py"),
         "--workspace", str(game), "config", "init", "--credentials-file"],
        cwd=tmp_path, env=env, text=True, capture_output=True,
    )
    assert initialized.returncode == 0, initialized.stderr
    assert (game / ".arcane-forge/agent.env").is_file()
    assert ".arcane-forge/agent.env" in (game / ".gitignore").read_text()


def test_install_excludes_local_material_and_replacement_preserves_previous_skill(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    # Use the real package so installation checks the public supporting files too.
    import shutil
    shutil.copytree(ROOT / "skills/arcane-forge-game-agent", source, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    for relative in (".env", ".arcane-forge/auth.json", "scripts/__pycache__/cached.pyc",
                     "scripts/.venv/local.txt", "assets/node_modules/local.txt", "saved.tar.gz"):
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("PRIVATE_TEST_SENTINEL")
    destination = tmp_path / "agent/skills/arcane-forge-game-agent"
    installer.install(source, destination)
    assert not any("PRIVATE_TEST_SENTINEL" in p.read_text(errors="ignore")
                   for p in destination.rglob("*") if p.is_file())
    old = destination / "old-local-file.txt"
    old.write_text("preserve this installation")
    with pytest.raises(ValueError, match="already exists"):
        installer.install(source, destination)
    assert old.read_text() == "preserve this installation"
    backup = installer.install(source, destination, replace=True)
    assert backup.parent == destination.parent.parent / "skill-backups"
    assert (backup / old.name).read_text() == "preserve this installation"
    assert not (destination / old.name).exists()


def test_install_refuses_unrelated_destination_and_symlinks(tmp_path):
    source = ROOT / "skills/arcane-forge-game-agent"
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("keep")
    with pytest.raises(ValueError, match="not a skill"):
        installer.install(source, unrelated, replace=True)
    link = tmp_path / "link"
    link.symlink_to(unrelated, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        installer.install(source, link, replace=True)
    assert (unrelated / "keep.txt").read_text() == "keep"
