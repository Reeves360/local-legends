"""External versioned JSON save store with atomic writes, backups, and reconciliation.

Save Path Resolution Order:
    1. Explicit `save_dir` argument (future `hermes_adapter/` may pass a verified
       Hermes persistent data directory here once `H-05` is answered).
    2. `LOCAL_LEGENDS_SAVE_DIR` environment variable.
    3. OS-standard user-data directory:
       - Windows: `%LOCALAPPDATA%/local-legends`
       - macOS:   `~/Library/Application Support/local-legends`
       - Linux:   `${XDG_DATA_HOME:-~/.local/share}/local-legends`
    Saves always live outside the plugin/package installation directory.

Reconciliation on Load:
    Derived fields are never blindly trusted from disk:
    - Each character's `level` is reconciled against the exact closed-form XP
      curve from `engine/balance.py` (`XP_BASE`, `XP_STEP`).
    - Profile `unlocked_slots` is reconciled against the sum of derived party
      member levels (`PARTY_UNLOCK_THRESHOLDS`, `MAX_PARTY_SIZE`).

Boundary:
    Imports `engine.balance` and `engine.models` only (zero imports from
    other engine modules, `sage/`, or `hermes_adapter/`).
"""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

from local_legends.engine import balance
from local_legends.engine.models import ModelValidationError, Profile
from local_legends.storage.migrations import (
    DEFAULT_MIGRATION_REGISTRY,
    MigrationError,
    MigrationRegistry,
    validate_schema_version,
)

Clock = Callable[[], datetime]

SAVE_DIR_ENV_VAR: Final[str] = "LOCAL_LEGENDS_SAVE_DIR"
APP_DIR_NAME: Final[str] = "local-legends"
PROFILE_FILENAME: Final[str] = "profile.json"
BACKUP_FILENAME: Final[str] = "profile.json.bak"
BACKUPS_SUBDIR: Final[str] = "backups"


@dataclass(frozen=True, slots=True)
class SaveResult:
    """Structured outcome of writing a save file."""

    ok: bool
    code: str
    message: str
    path: Path | None = None
    backup_path: Path | None = None


@dataclass(frozen=True, slots=True)
class LoadResult:
    """Structured outcome of loading, migrating, or recovering a save file."""

    ok: bool
    code: str
    message: str
    profile: Profile | None = None
    path: Path | None = None
    migrated_from: int | None = None
    backup_path: Path | None = None
    reconciliations: tuple[str, ...] = ()


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now(clock: Clock | None) -> datetime:
    now = (clock or _default_clock)()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return now.astimezone(timezone.utc)


def _timestamp_slug(clock: Clock | None) -> str:
    return _utc_now(clock).strftime("%Y%m%dT%H%M%SZ")


def _timestamp_iso(clock: Clock | None) -> str:
    return _utc_now(clock).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def resolve_save_dir(
    *,
    explicit_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home_dir: Path | None = None,
) -> Path:
    """Resolve the external save directory strictly outside plugin code."""
    if explicit_dir is not None:
        explicit_str = str(explicit_dir).strip()
        if not explicit_str:
            raise ValueError("explicit_dir must not be empty.")
        return Path(explicit_str).expanduser().resolve()

    active_env = os.environ if env is None else env
    env_override = active_env.get(SAVE_DIR_ENV_VAR, "").strip()
    if env_override:
        return Path(env_override).expanduser().resolve()

    active_platform = sys.platform if platform is None else platform
    home = Path.home() if home_dir is None else home_dir

    if active_platform == "win32":
        local_app_data = active_env.get("LOCALAPPDATA", "").strip()
        base = Path(local_app_data) if local_app_data else (home / "AppData" / "Local")
        return (base / APP_DIR_NAME).expanduser()

    if active_platform == "darwin":
        return (home / "Library" / "Application Support" / APP_DIR_NAME).expanduser()

    xdg_data_home = active_env.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg_data_home) if xdg_data_home else (home / ".local" / "share")
    return (base / APP_DIR_NAME).expanduser()


def _serialize_deterministic_json(data: Mapping[str, Any]) -> bytes:
    """Serialize to deterministic UTF-8 JSON (sorted keys, 2-space indent, trailing newline)."""
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return text.encode("utf-8")


def _atomic_write_bytes(target_path: Path, payload: bytes) -> None:
    """Atomically write bytes via same-directory temp file + flush + fsync + os.replace.

    Closes the file handle before `os.replace` for full Windows compatibility.
    Cleans up any temp file if writing or replacing fails so `target_path` is
    never truncated or left half-written.
    """
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target_path.parent,
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _derive_level_from_xp(xp: int) -> int:
    """Exact closed-form level formula matching `engine/balance.py`."""
    base = balance.XP_BASE
    step = balance.XP_STEP
    if step == 0:
        return balance.STARTING_CHARACTER_LEVEL + (xp // base)
    linear_coeff = 2 * base - step
    discriminant = linear_coeff * linear_coeff + 8 * step * xp
    k = (math.isqrt(discriminant) - linear_coeff) // (2 * step)
    return balance.STARTING_CHARACTER_LEVEL + k


def _derive_unlocked_slots_from_profile_level(total_level: int) -> int:
    """Exact unlocked-slot derivation from `engine/balance.py`."""
    unlocks = sum(
        1 for threshold in balance.PARTY_UNLOCK_THRESHOLDS if total_level >= threshold
    )
    return min(balance.MAX_PARTY_SIZE, balance.STARTING_UNLOCKED_SLOTS + unlocks)


def _reconcile_derived_fields(
    raw_data: Mapping[str, Any],
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Reconcile derived character levels and unlocked_slots without trusting stored values.

    Only reconciles well-typed integer values; malformed types or negative XP are
    left intact so `Profile.from_dict` rejects them cleanly as corrupt schema.
    """
    reconciled: dict[str, Any] = copy.deepcopy(dict(raw_data))
    notes: list[str] = []

    raw_chars = reconciled.get("characters")
    if isinstance(raw_chars, list):
        derived_levels: list[int] = []
        all_chars_valid_xp = True

        for char in raw_chars:
            if not isinstance(char, dict):
                all_chars_valid_xp = False
                continue
            xp = char.get("xp")
            stored_level = char.get("level")
            if (
                isinstance(xp, bool)
                or not isinstance(xp, int)
                or xp < 0
                or isinstance(stored_level, bool)
                or not isinstance(stored_level, int)
                or stored_level < balance.STARTING_CHARACTER_LEVEL
            ):
                all_chars_valid_xp = False
                continue

            derived_lvl = _derive_level_from_xp(xp)
            derived_levels.append(derived_lvl)
            if stored_level != derived_lvl:
                char_label = char.get("id", "<unknown>")
                char["level"] = derived_lvl
                notes.append(
                    f"character {char_label}: level {stored_level} -> {derived_lvl} (from xp={xp})"
                )

        if all_chars_valid_xp:
            stored_slots = reconciled.get("unlocked_slots")
            if (
                not isinstance(stored_slots, bool)
                and isinstance(stored_slots, int)
                and stored_slots >= balance.STARTING_UNLOCKED_SLOTS
            ):
                derived_slots = _derive_unlocked_slots_from_profile_level(sum(derived_levels))
                if stored_slots != derived_slots:
                    reconciled["unlocked_slots"] = derived_slots
                    notes.append(
                        f"profile.unlocked_slots: {stored_slots} -> {derived_slots} "
                        f"(from profile_level={sum(derived_levels)})"
                    )

    return reconciled, tuple(notes)


def save_profile(
    profile: Profile,
    *,
    save_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> SaveResult:
    """Atomically save `profile` to `profile.json`, preserving previous save as `profile.json.bak`."""
    if not isinstance(profile, Profile):
        return SaveResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    try:
        target_dir = resolve_save_dir(explicit_dir=save_dir, env=env)
        payload = _serialize_deterministic_json(profile.to_dict())
    except (ValueError, TypeError) as exc:
        return SaveResult(
            ok=False,
            code="SERIALIZATION_FAILED",
            message=f"Could not serialize profile: {exc}",
        )

    profile_path = target_dir / PROFILE_FILENAME
    backup_path = target_dir / BACKUP_FILENAME
    written_backup: Path | None = None

    try:
        if profile_path.exists():
            previous_bytes = profile_path.read_bytes()
            _atomic_write_bytes(backup_path, previous_bytes)
            written_backup = backup_path
        _atomic_write_bytes(profile_path, payload)
    except OSError as exc:
        return SaveResult(
            ok=False,
            code="SAVE_FAILED",
            message=f"Failed to write save file atomically: {exc}",
            path=profile_path,
            backup_path=written_backup,
        )

    return SaveResult(
        ok=True,
        code="SAVED",
        message=f"Saved profile to {profile_path}.",
        path=profile_path,
        backup_path=written_backup,
    )


def _parse_json_bytes(raw_bytes: bytes) -> tuple[dict[str, Any] | None, str | None]:
    try:
        decoded = raw_bytes.decode("utf-8")
        parsed = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"Save file contains invalid JSON: {exc}"
    if not isinstance(parsed, dict):
        return None, "Save file root must be a JSON object."
    return parsed, None


def load_profile(
    *,
    save_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    migration_registry: MigrationRegistry = DEFAULT_MIGRATION_REGISTRY,
    target_version: int = balance.CURRENT_SCHEMA_VERSION,
    clock: Clock | None = None,
) -> LoadResult:
    """Safely load, migrate (if older), validate, and reconcile `profile.json`.

    - Missing save: returns `NO_SAVE_FOUND` and creates nothing on disk.
    - Corrupt JSON / invalid schema / future version: returns a structured error
      and leaves `profile.json` byte-for-byte untouched (never auto-recovers or
      silently overwrites).
    - Older schema_version: creates a timestamped pre-migration backup in
      `backups/`, runs sequential migrations, validates through `Profile.from_dict`,
      reconciles derived fields, and writes atomically — rolling back on any error.
    """
    try:
        target_dir = resolve_save_dir(explicit_dir=save_dir, env=env)
    except ValueError as exc:
        return LoadResult(ok=False, code="INVALID_SAVE_DIR", message=str(exc))

    profile_path = target_dir / PROFILE_FILENAME
    if not profile_path.exists():
        return LoadResult(
            ok=False,
            code="NO_SAVE_FOUND",
            message=f"No save file found at {profile_path}.",
            path=profile_path,
        )

    try:
        raw_bytes = profile_path.read_bytes()
    except OSError as exc:
        return LoadResult(
            ok=False,
            code="READ_FAILED",
            message=f"Failed to read save file: {exc}",
            path=profile_path,
        )

    raw_data, parse_err = _parse_json_bytes(raw_bytes)
    if parse_err is not None or raw_data is None:
        return LoadResult(
            ok=False,
            code="CORRUPT_SAVE",
            message=parse_err or "Corrupt save file.",
            path=profile_path,
        )

    try:
        stored_version = validate_schema_version(raw_data)
    except MigrationError as exc:
        return LoadResult(
            ok=False,
            code=exc.code,
            message=exc.message,
            path=profile_path,
        )

    if stored_version > target_version:
        return LoadResult(
            ok=False,
            code="UNSUPPORTED_FUTURE_VERSION",
            message=(
                f"Save schema_version {stored_version} is newer than supported "
                f"version {target_version}. Please update Local Legends."
            ),
            path=profile_path,
        )

    if stored_version < target_version:
        return _migrate_and_load(
            raw_bytes=raw_bytes,
            raw_data=raw_data,
            stored_version=stored_version,
            target_version=target_version,
            target_dir=target_dir,
            profile_path=profile_path,
            migration_registry=migration_registry,
            clock=clock,
        )

    # Current version: reconcile derived fields and validate strictly.
    reconciled_data, reconciliations = _reconcile_derived_fields(raw_data)
    try:
        profile = Profile.from_dict(reconciled_data)
    except ModelValidationError as exc:
        return LoadResult(
            ok=False,
            code="CORRUPT_SAVE",
            message=f"Save failed schema validation ({exc.code}): {exc}",
            path=profile_path,
        )

    return LoadResult(
        ok=True,
        code="LOADED",
        message=f"Loaded profile from {profile_path}.",
        profile=profile,
        path=profile_path,
        reconciliations=reconciliations,
    )


def _migrate_and_load(
    *,
    raw_bytes: bytes,
    raw_data: Mapping[str, Any],
    stored_version: int,
    target_version: int,
    target_dir: Path,
    profile_path: Path,
    migration_registry: MigrationRegistry,
    clock: Clock | None,
) -> LoadResult:
    """Create timestamped pre-migration backup, migrate, validate, save, or roll back."""
    try:
        now_utc = _utc_now(clock)
        ts_slug = now_utc.strftime("%Y%m%dT%H%M%SZ")
        migration_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError as exc:
        return LoadResult(
            ok=False,
            code="INVALID_CLOCK",
            message=str(exc),
            path=profile_path,
        )

    pre_mig_backup = (
        target_dir / BACKUPS_SUBDIR / f"profile.v{stored_version}.{ts_slug}.bak"
    )
    try:
        _atomic_write_bytes(pre_mig_backup, raw_bytes)
    except OSError as exc:
        return LoadResult(
            ok=False,
            code="MIGRATION_BACKUP_FAILED",
            message=f"Could not create pre-migration backup: {exc}",
            path=profile_path,
        )

    try:
        outcome = migration_registry.migrate(
            raw_data,
            target_version=target_version,
            migration_timestamp=migration_iso,
        )
        reconciled_data, reconciliations = _reconcile_derived_fields(outcome.data)
        profile = Profile.from_dict(reconciled_data)
        migrated_bytes = _serialize_deterministic_json(profile.to_dict())
        _atomic_write_bytes(profile_path, migrated_bytes)
    except (MigrationError, ModelValidationError, OSError) as exc:
        # Roll back to exact pre-migration bytes so original save remains untouched.
        try:
            backup_bytes = pre_mig_backup.read_bytes()
            if not profile_path.exists() or profile_path.read_bytes() != backup_bytes:
                _atomic_write_bytes(profile_path, backup_bytes)
        except OSError:
            pass
        code = exc.code if isinstance(exc, MigrationError) else "MIGRATION_VALIDATION_FAILED"
        return LoadResult(
            ok=False,
            code=code,
            message=f"Migration v{stored_version} -> v{target_version} aborted: {exc}",
            path=profile_path,
            backup_path=pre_mig_backup,
        )

    return LoadResult(
        ok=True,
        code="MIGRATED_AND_LOADED",
        message=(
            f"Migrated save from v{stored_version} to v{target_version} "
            f"(backup saved at {pre_mig_backup})."
        ),
        profile=profile,
        path=profile_path,
        migrated_from=stored_version,
        backup_path=pre_mig_backup,
        reconciliations=reconciliations,
    )


def recover_from_backup(
    *,
    save_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    migration_registry: MigrationRegistry = DEFAULT_MIGRATION_REGISTRY,
    target_version: int = balance.CURRENT_SCHEMA_VERSION,
    clock: Clock | None = None,
) -> LoadResult:
    """Explicitly restore `profile.json` from `profile.json.bak`.

    Never called automatically by `load_profile`. Validates the backup
    thoroughly before touching `profile.json`; if the backup itself is corrupt,
    `profile.json` is left untouched.
    """
    try:
        target_dir = resolve_save_dir(explicit_dir=save_dir, env=env)
    except ValueError as exc:
        return LoadResult(ok=False, code="INVALID_SAVE_DIR", message=str(exc))

    profile_path = target_dir / PROFILE_FILENAME
    backup_path = target_dir / BACKUP_FILENAME

    if not backup_path.exists():
        return LoadResult(
            ok=False,
            code="NO_BACKUP_FOUND",
            message=f"No backup file found at {backup_path}.",
            path=profile_path,
            backup_path=backup_path,
        )

    try:
        backup_bytes = backup_path.read_bytes()
    except OSError as exc:
        return LoadResult(
            ok=False,
            code="READ_FAILED",
            message=f"Failed to read backup file: {exc}",
            path=profile_path,
            backup_path=backup_path,
        )

    raw_data, parse_err = _parse_json_bytes(backup_bytes)
    if parse_err is not None or raw_data is None:
        return LoadResult(
            ok=False,
            code="CORRUPT_BACKUP",
            message=f"Backup file is corrupt: {parse_err}",
            path=profile_path,
            backup_path=backup_path,
        )

    try:
        stored_version = validate_schema_version(raw_data)
        if stored_version > target_version:
            return LoadResult(
                ok=False,
                code="UNSUPPORTED_FUTURE_VERSION",
                message=(
                    f"Backup schema_version {stored_version} is newer than supported "
                    f"version {target_version}."
                ),
                path=profile_path,
                backup_path=backup_path,
            )
        migrated_from: int | None = None
        if stored_version < target_version:
            outcome = migration_registry.migrate(
                raw_data,
                target_version=target_version,
                migration_timestamp=_timestamp_iso(clock),
            )
            data_to_validate = outcome.data
            migrated_from = stored_version
        else:
            data_to_validate = raw_data

        reconciled_data, reconciliations = _reconcile_derived_fields(data_to_validate)
        profile = Profile.from_dict(reconciled_data)
        restored_bytes = _serialize_deterministic_json(profile.to_dict())
        _atomic_write_bytes(profile_path, restored_bytes)
    except (MigrationError, ModelValidationError, OSError) as exc:
        return LoadResult(
            ok=False,
            code="CORRUPT_BACKUP",
            message=f"Could not recover from backup: {exc}",
            path=profile_path,
            backup_path=backup_path,
        )

    return LoadResult(
        ok=True,
        code="RECOVERED_FROM_BACKUP",
        message=f"Restored {profile_path} from backup {backup_path}.",
        profile=profile,
        path=profile_path,
        migrated_from=migrated_from,
        backup_path=backup_path,
        reconciliations=reconciliations,
    )


__all__ = [
    "APP_DIR_NAME",
    "BACKUPS_SUBDIR",
    "BACKUP_FILENAME",
    "Clock",
    "LoadResult",
    "PROFILE_FILENAME",
    "SAVE_DIR_ENV_VAR",
    "SaveResult",
    "load_profile",
    "recover_from_backup",
    "resolve_save_dir",
    "save_profile",
]
