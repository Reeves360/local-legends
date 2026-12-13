"""Unit tests for Milestone 6 Task 6.1 — external save path, atomic writes, backups, and reconciliation."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path

import pytest

import local_legends
from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.models import CompletedQuestRecord, InventoryEntry, Profile
from local_legends.engine.party import add_character, unlocked_slots_for_profile
from local_legends.engine.progression import cumulative_xp_for_level, level_for_xp
from local_legends.storage.save_store import (
    BACKUP_FILENAME,
    PROFILE_FILENAME,
    SAVE_DIR_ENV_VAR,
    load_profile,
    recover_from_backup,
    resolve_save_dir,
    save_profile,
)

T0 = "2026-12-10T23:00:00Z"
T1 = "2026-12-10T23:30:00Z"


def _sample_profile(*, gold: int = 1200, level: int = 5) -> Profile:
    prof = Profile(profile_id="prof_save", created_at=T0, updated_at=T0)
    c1 = build_character(
        created_at=T0,
        character_id="c1",
        name="Lyra",
        character_class="artificer",
        gender="female",
        ancestry="elf",
        appearance={"height": "tall", "hair": "silver braided"},
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    xp = cumulative_xp_for_level(level)
    prof.characters[0].xp = xp
    prof.characters[0].level = level
    prof.lifetime_xp = xp
    prof.gold = gold
    prof.inventory.append(
        InventoryEntry(item_id="item_rusty_compiler_staff", quantity=1, acquired_at=T0)
    )
    prof.characters[0].equipped.weapon = "item_rusty_compiler_staff"
    prof.completed_quests["forge_install_harness"] = CompletedQuestRecord(
        completed_at=T0,
        character_id="c1",
        verification_mode="structured_evidence",
        base_xp=100,
        bonus_xp=0,
        effective_xp=100,
        gold_awarded=300,
    )
    return prof


def test_resolve_save_dir_priority_and_all_os_fallbacks(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    explicit = tmp_path / "explicit_save"
    env_dir = tmp_path / "env_save"

    # 1. Explicit path beats env var and OS defaults.
    resolved = resolve_save_dir(
        explicit_dir=explicit,
        env={SAVE_DIR_ENV_VAR: str(env_dir), "LOCALAPPDATA": str(tmp_path / "lad")},
        platform="win32",
        home_dir=fake_home,
    )
    assert resolved == explicit.resolve()

    # 2. LOCAL_LEGENDS_SAVE_DIR beats OS defaults.
    resolved_env = resolve_save_dir(
        env={SAVE_DIR_ENV_VAR: str(env_dir), "XDG_DATA_HOME": str(tmp_path / "xdg")},
        platform="linux",
        home_dir=fake_home,
    )
    assert resolved_env == env_dir.resolve()

    # 3. Windows: %LOCALAPPDATA%/local-legends (and fallback if unset).
    lad = tmp_path / "LocalAppData"
    assert (
        resolve_save_dir(env={"LOCALAPPDATA": str(lad)}, platform="win32", home_dir=fake_home)
        == lad / "local-legends"
    )
    assert (
        resolve_save_dir(env={}, platform="win32", home_dir=fake_home)
        == fake_home / "AppData" / "Local" / "local-legends"
    )

    # 4. macOS: ~/Library/Application Support/local-legends.
    assert (
        resolve_save_dir(env={}, platform="darwin", home_dir=fake_home)
        == fake_home / "Library" / "Application Support" / "local-legends"
    )

    # 5. Linux: $XDG_DATA_HOME/local-legends or ~/.local/share/local-legends.
    xdg = tmp_path / "xdg_data"
    assert (
        resolve_save_dir(env={"XDG_DATA_HOME": str(xdg)}, platform="linux", home_dir=fake_home)
        == xdg / "local-legends"
    )
    assert (
        resolve_save_dir(env={}, platform="linux", home_dir=fake_home)
        == fake_home / ".local" / "share" / "local-legends"
    )


def test_default_save_dir_is_strictly_outside_package_tree() -> None:
    package_root = Path(local_legends.__file__).resolve().parent
    # Resolve OS default with no LOCAL_LEGENDS_SAVE_DIR override.
    clean_env = {k: v for k, v in os.environ.items() if k != SAVE_DIR_ENV_VAR}
    default_dir = resolve_save_dir(env=clean_env).resolve()

    assert not default_dir.is_relative_to(package_root), (
        f"Default save dir {default_dir} must live outside package tree {package_root}"
    )


def test_save_and_reload_round_trip_deterministic_json_and_rolling_backup(tmp_path: Path) -> None:
    save_dir = tmp_path / "saves"
    prof1 = _sample_profile(gold=1200, level=5)

    res1 = save_profile(prof1, save_dir=save_dir)
    assert res1.ok is True
    assert res1.code == "SAVED"
    assert res1.backup_path is None

    profile_file = save_dir / PROFILE_FILENAME
    backup_file = save_dir / BACKUP_FILENAME
    assert profile_file.is_file()
    assert not backup_file.exists()

    # Deterministic JSON: UTF-8, sorted keys, trailing newline, no leftover .tmp files.
    raw_text_1 = profile_file.read_text(encoding="utf-8")
    assert raw_text_1.endswith("\n")
    assert raw_text_1 == json.dumps(prof1.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    assert not list(save_dir.glob("*.tmp"))

    loaded1 = load_profile(save_dir=save_dir)
    assert loaded1.ok is True
    assert loaded1.code == "LOADED"
    assert loaded1.profile == prof1
    assert loaded1.reconciliations == ()

    # Second save rotates prior profile.json into profile.json.bak.
    prof2 = _sample_profile(gold=2500, level=6)
    prof2.updated_at = T1
    res2 = save_profile(prof2, save_dir=save_dir)
    assert res2.ok is True
    assert res2.backup_path == backup_file
    assert backup_file.read_text(encoding="utf-8") == raw_text_1

    loaded2 = load_profile(save_dir=save_dir)
    assert loaded2.ok is True
    assert loaded2.profile == prof2
    assert not list(save_dir.glob("*.tmp"))


def test_failed_write_never_truncates_existing_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_dir = tmp_path / "saves"
    prof1 = _sample_profile(gold=1200, level=5)
    assert save_profile(prof1, save_dir=save_dir).ok is True

    profile_file = save_dir / PROFILE_FILENAME
    original_bytes = profile_file.read_bytes()

    # Simulate an OS crash during os.replace while saving updated state.
    real_replace = os.replace
    call_count = {"n": 0}

    def failing_replace(src: object, dst: object) -> None:
        call_count["n"] += 1
        # Allow backup write (call 1), fail on profile.json replacement (call 2).
        if Path(str(dst)).name == PROFILE_FILENAME:
            raise OSError("Simulated power loss during atomic replace")
        real_replace(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", failing_replace)

    prof2 = _sample_profile(gold=9999, level=10)
    res_fail = save_profile(prof2, save_dir=save_dir)
    assert res_fail.ok is False
    assert res_fail.code == "SAVE_FAILED"

    # Existing profile.json is byte-for-byte intact and no stray .tmp files remain!
    assert profile_file.read_bytes() == original_bytes
    assert not list(save_dir.glob("*.tmp"))

    monkeypatch.undo()
    reloaded = load_profile(save_dir=save_dir)
    assert reloaded.ok is True
    assert reloaded.profile == prof1


def test_load_missing_and_corrupt_files_leave_disk_untouched(tmp_path: Path) -> None:
    # 1. Missing directory / file: structured NO_SAVE_FOUND, nothing created on disk.
    missing_dir = tmp_path / "does_not_exist_yet"
    res_missing = load_profile(save_dir=missing_dir)
    assert res_missing.ok is False
    assert res_missing.code == "NO_SAVE_FOUND"
    assert res_missing.profile is None
    assert not missing_dir.exists()

    # 2. Truncated / corrupt JSON: CORRUPT_SAVE, file left byte-for-byte untouched.
    save_dir = tmp_path / "corrupt_case"
    prof = _sample_profile()
    assert save_profile(prof, save_dir=save_dir).ok is True
    assert save_profile(prof, save_dir=save_dir).ok is True  # creates valid .bak

    profile_file = save_dir / PROFILE_FILENAME
    corrupt_bytes = b'{"schema_version": 1, "gold": '
    profile_file.write_bytes(corrupt_bytes)

    res_corrupt = load_profile(save_dir=save_dir)
    assert res_corrupt.ok is False
    assert res_corrupt.code == "CORRUPT_SAVE"
    assert res_corrupt.profile is None
    # Must NOT auto-recover silently or overwrite corrupt file.
    assert profile_file.read_bytes() == corrupt_bytes

    # 3. Schema-invalid JSON (extra key): CORRUPT_SAVE, file untouched.
    bad_schema = prof.to_dict()
    bad_schema["injected_cheat"] = True
    bad_schema_bytes = (json.dumps(bad_schema) + "\n").encode("utf-8")
    profile_file.write_bytes(bad_schema_bytes)
    res_bad_schema = load_profile(save_dir=save_dir)
    assert res_bad_schema.ok is False
    assert res_bad_schema.code == "CORRUPT_SAVE"
    assert profile_file.read_bytes() == bad_schema_bytes

    # 4. Missing or non-int schema_version: INVALID_SCHEMA_VERSION, file untouched.
    no_ver = prof.to_dict()
    no_ver["schema_version"] = "1"
    no_ver_bytes = (json.dumps(no_ver) + "\n").encode("utf-8")
    profile_file.write_bytes(no_ver_bytes)
    res_no_ver = load_profile(save_dir=save_dir)
    assert res_no_ver.ok is False
    assert res_no_ver.code == "INVALID_SCHEMA_VERSION"
    assert profile_file.read_bytes() == no_ver_bytes


def test_explicit_recover_from_backup_and_corrupt_backup_guard(tmp_path: Path) -> None:
    save_dir = tmp_path / "recovery"

    # No backup exists yet.
    assert recover_from_backup(save_dir=save_dir).code == "NO_BACKUP_FOUND"

    prof_good = _sample_profile(gold=1200, level=5)
    prof_newer = _sample_profile(gold=2400, level=6)
    assert save_profile(prof_good, save_dir=save_dir).ok is True
    assert save_profile(prof_newer, save_dir=save_dir).ok is True

    # Corrupt primary profile.json; load_profile must NOT auto-recover.
    profile_file = save_dir / PROFILE_FILENAME
    profile_file.write_bytes(b"NOT VALID JSON")
    assert load_profile(save_dir=save_dir).code == "CORRUPT_SAVE"

    # Explicit recovery restores profile.json.bak (prof_good) cleanly.
    res_rec = recover_from_backup(save_dir=save_dir)
    assert res_rec.ok is True
    assert res_rec.code == "RECOVERED_FROM_BACKUP"
    assert res_rec.profile == prof_good

    reloaded = load_profile(save_dir=save_dir)
    assert reloaded.ok is True
    assert reloaded.profile == prof_good

    # If backup itself is corrupt, recover_from_backup fails and leaves profile.json untouched.
    good_bytes = profile_file.read_bytes()
    (save_dir / BACKUP_FILENAME).write_bytes(b"{broken backup")
    res_bad_bak = recover_from_backup(save_dir=save_dir)
    assert res_bad_bak.ok is False
    assert res_bad_bak.code == "CORRUPT_BACKUP"
    assert profile_file.read_bytes() == good_bytes


def test_load_reconciles_tampered_levels_and_unlocked_slots(tmp_path: Path) -> None:
    # Case 1: Tampered UP (xp=0 -> true Lv 1, tampered level=99 & unlocked_slots=5).
    dir_up = tmp_path / "tampered_up"
    prof = _sample_profile(gold=300, level=1)
    raw_up = prof.to_dict()
    raw_up["characters"][0]["xp"] = 0
    raw_up["characters"][0]["level"] = 99
    raw_up["unlocked_slots"] = 5
    dir_up.mkdir(parents=True)
    (dir_up / PROFILE_FILENAME).write_text(json.dumps(raw_up, indent=2) + "\n", encoding="utf-8")

    res_up = load_profile(save_dir=dir_up)
    assert res_up.ok is True
    assert res_up.profile is not None
    assert res_up.profile.characters[0].level == level_for_xp(0) == 1
    assert res_up.profile.unlocked_slots == unlocked_slots_for_profile(res_up.profile) == 1
    assert len(res_up.reconciliations) == 2

    # Case 2: Stale DOWN (Char 1 xp=5160 -> true Lv 25 + Char 2 xp=0 -> Lv 1,
    # stored level=1 on Char 1 and stored unlocked_slots=1).
    dir_down = tmp_path / "stale_down"
    prof2 = _sample_profile(gold=15000, level=25)
    c2 = build_character(
        created_at=T0,
        character_id="c2",
        name="Bram",
        character_class="scholar",
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof2, c2).ok is True
    raw_down = prof2.to_dict()
    raw_down["characters"][0]["level"] = 1
    raw_down["unlocked_slots"] = 1
    dir_down.mkdir(parents=True)
    (dir_down / PROFILE_FILENAME).write_text(json.dumps(raw_down, indent=2) + "\n", encoding="utf-8")

    res_down = load_profile(save_dir=dir_down)
    assert res_down.ok is True
    assert res_down.profile is not None
    assert res_down.profile.characters[0].level == 25
    assert res_down.profile.characters[1].level == 1
    assert res_down.profile.unlocked_slots == 2
    assert len(res_down.reconciliations) == 2

    # Case 3: Tampered party with 2 Level-1 characters (xp=0 each -> derived unlocked_slots=1 < 2)
    # is rejected as CORRUPT_SAVE after reconciliation!
    dir_illegal = tmp_path / "illegal_party"
    raw_illegal = prof2.to_dict()
    raw_illegal["characters"][0]["xp"] = 0
    raw_illegal["characters"][0]["level"] = 99
    raw_illegal["unlocked_slots"] = 5
    dir_illegal.mkdir(parents=True)
    illegal_bytes = (json.dumps(raw_illegal, indent=2) + "\n").encode("utf-8")
    (dir_illegal / PROFILE_FILENAME).write_bytes(illegal_bytes)

    res_illegal = load_profile(save_dir=dir_illegal)
    assert res_illegal.ok is False
    assert res_illegal.code == "CORRUPT_SAVE"
    assert (dir_illegal / PROFILE_FILENAME).read_bytes() == illegal_bytes
