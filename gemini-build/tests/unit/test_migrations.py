"""Unit tests for Milestone 6 Task 6.2 — sequential save migrations, backups, and rollback."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.models import Profile
from local_legends.engine.party import add_character
from local_legends.storage.migrations import (
    DEFAULT_MIGRATION_REGISTRY,
    MigrationRegistry,
)
from local_legends.storage.save_store import (
    BACKUPS_SUBDIR,
    PROFILE_FILENAME,
    load_profile,
    save_profile,
)

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def _make_v1_profile(save_dir: Path) -> tuple[Profile, bytes]:
    prof = Profile(profile_id="prof_mig", created_at=T0_ISO, updated_at=T0_ISO)
    c1 = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class="artificer",
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    prof.gold = 900
    assert save_profile(prof, save_dir=save_dir).ok is True
    raw_bytes = (save_dir / PROFILE_FILENAME).read_bytes()
    return prof, raw_bytes


def test_default_production_registry_does_not_invent_real_v2_schema() -> None:
    assert balance.CURRENT_SCHEMA_VERSION == 1
    assert DEFAULT_MIGRATION_REGISTRY.has_step(1) is False


def test_synthetic_v1_to_v2_migration_creates_backup_and_persists(tmp_path: Path) -> None:
    save_dir = tmp_path / "mig_v1_v2"
    _, original_bytes = _make_v1_profile(save_dir)

    registry = MigrationRegistry()

    def migrate_v1_to_v2(data: dict[str, Any]) -> dict[str, Any]:
        # Synthetic pure step: toggle concise_mode and bump schema_version to 2.
        data["preferences"]["concise_mode"] = True
        data["schema_version"] = 2
        return data

    registry.register(1, 2, migrate_v1_to_v2)

    res = load_profile(
        save_dir=save_dir,
        migration_registry=registry,
        target_version=2,
        clock=_clock,
    )
    assert res.ok is True
    assert res.code == "MIGRATED_AND_LOADED"
    assert res.migrated_from == 1
    assert res.profile is not None
    assert res.profile.schema_version == 2
    assert res.profile.preferences.concise_mode is True
    assert res.profile.gold == 900

    # Pre-migration timestamped backup exists and matches exact original v1 bytes.
    assert res.backup_path is not None
    assert res.backup_path.parent == save_dir / BACKUPS_SUBDIR
    assert res.backup_path.name == "profile.v1.20261210T230000Z.bak"
    assert res.backup_path.read_bytes() == original_bytes

    # Migrated profile.json on disk now loads cleanly at v2 without re-migrating.
    reloaded = load_profile(
        save_dir=save_dir,
        migration_registry=registry,
        target_version=2,
        clock=_clock,
    )
    assert reloaded.ok is True
    assert reloaded.code == "LOADED"
    assert reloaded.migrated_from is None
    assert reloaded.profile == res.profile


def test_synthetic_multi_hop_v1_to_v2_to_v3_migration_runs_sequentially(tmp_path: Path) -> None:
    save_dir = tmp_path / "mig_v1_v3"
    _, original_bytes = _make_v1_profile(save_dir)

    call_log: list[str] = []
    registry = MigrationRegistry()

    def step_1_to_2(data: dict[str, Any]) -> dict[str, Any]:
        call_log.append("1->2")
        data["preferences"]["concise_mode"] = True
        data["schema_version"] = 2
        return data

    def step_2_to_3(data: dict[str, Any]) -> dict[str, Any]:
        call_log.append("2->3")
        assert data["schema_version"] == 2
        assert data["preferences"]["concise_mode"] is True
        data["updated_at"] = "2026-12-10T23:59:00Z"
        data["schema_version"] = 3
        return data

    registry.register(1, 2, step_1_to_2)
    registry.register(2, 3, step_2_to_3)

    res = load_profile(
        save_dir=save_dir,
        migration_registry=registry,
        target_version=3,
        clock=_clock,
    )
    assert res.ok is True
    assert res.code == "MIGRATED_AND_LOADED"
    assert res.migrated_from == 1
    assert call_log == ["1->2", "2->3"]
    assert res.profile is not None
    assert res.profile.schema_version == 3
    assert res.profile.updated_at == "2026-12-10T23:59:00Z"
    assert res.backup_path is not None
    assert res.backup_path.read_bytes() == original_bytes


def test_migration_failure_and_post_validation_failure_roll_back_cleanly(tmp_path: Path) -> None:
    # 1. Step raises an exception -> profile.json untouched, backup preserved.
    dir_exc = tmp_path / "mig_exc"
    _, orig_exc_bytes = _make_v1_profile(dir_exc)

    reg_exc = MigrationRegistry()

    def exploding_step(data: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("boom during v1 -> v2")

    reg_exc.register(1, 2, exploding_step)
    res_exc = load_profile(
        save_dir=dir_exc,
        migration_registry=reg_exc,
        target_version=2,
        clock=_clock,
    )
    assert res_exc.ok is False
    assert res_exc.code == "MIGRATION_STEP_FAILED"
    assert (dir_exc / PROFILE_FILENAME).read_bytes() == orig_exc_bytes
    assert res_exc.backup_path is not None
    assert res_exc.backup_path.read_bytes() == orig_exc_bytes

    # 2. Step produces schema-invalid output -> Profile.from_dict rejects -> rollback!
    dir_bad = tmp_path / "mig_bad_output"
    _, orig_bad_bytes = _make_v1_profile(dir_bad)

    reg_bad = MigrationRegistry()

    def corrupting_step(data: dict[str, Any]) -> dict[str, Any]:
        data["schema_version"] = 2
        data["unknown_broken_field"] = "invalid"
        return data

    reg_bad.register(1, 2, corrupting_step)
    res_bad = load_profile(
        save_dir=dir_bad,
        migration_registry=reg_bad,
        target_version=2,
        clock=_clock,
    )
    assert res_bad.ok is False
    assert res_bad.code == "MIGRATION_VALIDATION_FAILED"
    assert (dir_bad / PROFILE_FILENAME).read_bytes() == orig_bad_bytes

    # 3. Missing intermediate migration step -> cleanly aborted, file untouched.
    dir_gap = tmp_path / "mig_gap"
    _, orig_gap_bytes = _make_v1_profile(dir_gap)
    res_gap = load_profile(
        save_dir=dir_gap,
        migration_registry=MigrationRegistry(),
        target_version=2,
        clock=_clock,
    )
    assert res_gap.ok is False
    assert res_gap.code == "MISSING_MIGRATION_STEP"
    assert (dir_gap / PROFILE_FILENAME).read_bytes() == orig_gap_bytes


def test_future_schema_version_rejected_without_modifying_file(tmp_path: Path) -> None:
    save_dir = tmp_path / "future_ver"
    prof, _ = _make_v1_profile(save_dir)

    future_dict = prof.to_dict()
    future_dict["schema_version"] = 99
    future_bytes = (json.dumps(future_dict, indent=2) + "\n").encode("utf-8")
    (save_dir / PROFILE_FILENAME).write_bytes(future_bytes)

    res = load_profile(save_dir=save_dir, target_version=balance.CURRENT_SCHEMA_VERSION)
    assert res.ok is False
    assert res.code == "UNSUPPORTED_FUTURE_VERSION"
    assert res.profile is None
    assert (save_dir / PROFILE_FILENAME).read_bytes() == future_bytes
    assert not (save_dir / BACKUPS_SUBDIR).exists()
