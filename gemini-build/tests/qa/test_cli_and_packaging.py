"""Standalone CLI tests (scripted stdin + tmp dirs) and packaging verification."""

from __future__ import annotations

import io
import json
import os
import random
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import pytest

import local_legends
from local_legends.cli import run_cli

FIXED_NOW = datetime(2026, 12, 11, 19, 0, 0, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parents[2]


def _fixed_clock() -> datetime:
    return FIXED_NOW


def test_cli_first_run_onboarding_playthrough_and_reload(tmp_path: Path) -> None:
    save_dir = tmp_path / "cli_save"
    save_file = save_dir / "profile.json"

    # Run 1: First-run onboarding, create, verify quest, buy item, clean exit.
    script = "\n".join(
        [
            "not a command",
            "/legends create --name Rowan --class ranger --ancestry dwarf",
            '/legends verify forge_install_harness harness_or_tool=ollama output_snippet="ollama version 0.5.7"',
            "/legends buy item_rusty_compiler_staff",
            "exit",
        ]
    ) + "\n"
    out1 = io.StringIO()
    rc1 = run_cli(
        ["--save-dir", str(save_dir)],
        stdin=io.StringIO(script),
        stdout=out1,
        clock=_fixed_clock,
        rng=random.Random(11),
    )

    assert rc1 == 0
    text1 = out1.getvalue()
    assert "=== Local Legends Commands (/legends) ===" in text1
    assert "Commands must start with '/legends'" in text1
    assert "[Engine] +100 XP | +300g" in text1
    assert "Bought Rusty Compiler Staff" in text1
    assert "Farewell, adventurer" in text1
    assert save_file.is_file()

    # Run 2: Returning session loads saved state automatically and displays status.
    out2 = io.StringIO()
    rc2 = run_cli(
        ["--save-dir", str(save_dir)],
        stdin=io.StringIO("/legends status\nquit\n"),
        stdout=out2,
        clock=_fixed_clock,
        rng=random.Random(12),
    )

    assert rc2 == 0
    text2 = out2.getvalue()
    assert "Active: Rowan (dwarf ranger)" in text2
    assert "Level: 2" in text2
    assert "Gold: 0g" in text2


def test_cli_respects_local_legends_save_dir_env_var(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_save_dir = tmp_path / "env_save"
    monkeypatch.setenv("LOCAL_LEGENDS_SAVE_DIR", str(env_save_dir))

    out = io.StringIO()
    rc = run_cli(
        [],
        stdin=io.StringIO("/legends create --randomize\nexit\n"),
        stdout=out,
        clock=_fixed_clock,
        rng=random.Random(22),
    )

    assert rc == 0
    assert (env_save_dir / "profile.json").is_file()


def test_cli_handles_eof_and_ctrl_c_without_corrupting_save(tmp_path: Path) -> None:
    save_dir = tmp_path / "interrupt_save"
    save_file = save_dir / "profile.json"

    # 1. EOF immediately after creating character (no explicit exit command).
    out_eof = io.StringIO()
    rc_eof = run_cli(
        ["--save-dir", str(save_dir)],
        stdin=io.StringIO("/legends create --name Nia --class bard --ancestry halfling\n"),
        stdout=out_eof,
        clock=_fixed_clock,
        rng=random.Random(33),
    )
    assert rc_eof == 0
    assert save_file.is_file()
    valid_bytes = save_file.read_bytes()
    parsed = json.loads(valid_bytes.decode("utf-8"))
    assert parsed["characters"][0]["name"] == "Nia"

    # 2. Simulated Ctrl-C (KeyboardInterrupt) mid-session leaves save byte-for-byte intact.
    class InterruptingStdin:
        def __init__(self) -> None:
            self._calls = 0

        def readline(self) -> str:
            self._calls += 1
            if self._calls == 1:
                return "/legends status\n"
            raise KeyboardInterrupt

    out_int = io.StringIO()
    rc_int = run_cli(
        ["--save-dir", str(save_dir)],
        stdin=InterruptingStdin(),  # type: ignore[arg-type]
        stdout=out_int,
        clock=_fixed_clock,
        rng=random.Random(34),
    )
    assert rc_int == 0
    assert "Interrupted." in out_int.getvalue()
    assert save_file.read_bytes() == valid_bytes


def test_pyproject_metadata_is_valid_and_version_matches_package() -> None:
    pyproject_path = REPO_ROOT / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    assert data["build-system"]["build-backend"] == "setuptools.build_meta"
    project = data["project"]
    assert project["name"] == "local-legends"
    assert project["version"] == "0.2.0"
    assert local_legends.__version__ == project["version"]
    assert project["requires-python"] == ">=3.11"
    assert project["dependencies"] == []
    # Licensed under MIT; metadata and LICENSE file must agree.
    assert project["license"] == {"text": "MIT"}
    license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright (c) 2026 Steven Reeves" in license_text


def test_fresh_temp_copy_package_import_and_cli_subprocess_smoke(tmp_path: Path) -> None:
    """Copy package to a fresh temp tree, run `python -m local_legends --help` and a CLI session."""
    fresh_pkg_root = tmp_path / "fresh_pkg"
    external_save_dir = tmp_path / "external_cli_save"
    shutil.copytree(REPO_ROOT / "src" / "local_legends", fresh_pkg_root / "local_legends")

    env = {
        **os.environ,
        "PYTHONPATH": str(fresh_pkg_root),
        "LOCAL_LEGENDS_SAVE_DIR": str(external_save_dir),
    }

    # 1. `python -m local_legends --help` works from the isolated fresh package copy.
    help_proc = subprocess.run(
        [sys.executable, "-m", "local_legends", "--help"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--save-dir" in help_proc.stdout
    assert "The computer is your dungeon." in help_proc.stdout

    # 2. `python -m local_legends --version` reports 0.2.0.
    ver_proc = subprocess.run(
        [sys.executable, "-m", "local_legends", "--version"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "0.2.0" in ver_proc.stdout

    # 3. Full interactive stdin playthrough writes ONLY to external_save_dir, never inside package tree.
    pkg_files_before = sorted(p.relative_to(fresh_pkg_root) for p in fresh_pkg_root.rglob("*.json"))
    cli_proc = subprocess.run(
        [sys.executable, "-m", "local_legends"],
        input=(
            "/legends create --name Mira --class alchemist --ancestry tiefling\n"
            '/legends verify forge_install_harness harness_or_tool=ollama output_snippet="ollama version 0.5.7"\n'
            "exit\n"
        ),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[Engine] +100 XP | +300g" in cli_proc.stdout
    assert (external_save_dir / "profile.json").is_file()
    pkg_files_after = sorted(p.relative_to(fresh_pkg_root) for p in fresh_pkg_root.rglob("*.json"))
    assert pkg_files_before == pkg_files_after == []


def test_cli_handles_broken_pipe_quietly_with_no_traceback(tmp_path: Path) -> None:
    """Regression test: piping CLI output to a reader that closes early exits cleanly."""
    save_dir = tmp_path / "broken_pipe_save"

    # 1. Direct unit test with a stream that raises BrokenPipeError after the first write.
    class BrokenPipeStdout:
        def __init__(self) -> None:
            self.writes = 0

        def write(self, text: str) -> int:
            self.writes += 1
            if self.writes >= 2:
                raise BrokenPipeError(32, "Broken pipe")
            return len(text)

        def flush(self) -> None:
            if self.writes >= 2:
                raise BrokenPipeError(32, "Broken pipe")

    rc = run_cli(
        ["--save-dir", str(save_dir)],
        stdin=io.StringIO("/legends status\nexit\n"),
        stdout=BrokenPipeStdout(),  # type: ignore[arg-type]
        clock=_fixed_clock,
        rng=random.Random(55),
    )
    assert rc == 0

    # 2. Subprocess pipe-close simulation (equivalent to `python -m local_legends | head -n 1`).
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT / "src"),
        "LOCAL_LEGENDS_SAVE_DIR": str(save_dir),
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "local_legends", "--save-dir", str(save_dir)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert proc.stdout is not None and proc.stdin is not None and proc.stderr is not None
    first_line = proc.stdout.readline()
    assert b"Local Legends" in first_line
    # Close reader end early while CLI still writes onboarding/help and processes stdin.
    proc.stdout.close()
    try:
        proc.stdin.write(b"/legends help\n" * 20)
        proc.stdin.flush()
    except OSError:
        pass
    proc.stdin.close()
    stderr_bytes = proc.stderr.read()
    proc.stderr.close()
    exit_code = proc.wait(timeout=10)

    stderr_text = stderr_bytes.decode("utf-8", errors="replace")
    assert exit_code == 0, f"Expected exit 0 on broken pipe, got {exit_code}: {stderr_text}"
    assert "Traceback" not in stderr_text
    assert "BrokenPipeError" not in stderr_text
