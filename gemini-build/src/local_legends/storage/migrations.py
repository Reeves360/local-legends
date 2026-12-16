"""Sequential pure-function save schema migration registry.

Each migration step transforms a plain dict from `version -> version + 1`
without mutating its input or performing any filesystem I/O.

Production migrations registered on `DEFAULT_MIGRATION_REGISTRY`:
- `v1 -> v2`: adds per-character `hp` (defaulting to full `balance.MAX_CHARACTER_HP`)
  and profile `last_activity` (set to the migration timestamp so existing saves
  never suffer retroactive decay).
"""

from __future__ import annotations

import copy
import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from local_legends.engine import balance

MigrationStep = Callable[..., dict[str, Any]]


class MigrationError(Exception):
    """Structured error raised when save schema migration cannot proceed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class MigrationOutcome:
    """Result of executing sequential migration steps on a raw save dict."""

    data: dict[str, Any]
    from_version: int
    to_version: int
    steps_applied: tuple[int, ...]


def validate_schema_version(raw_data: Mapping[str, Any]) -> int:
    """Validate and extract the integer `schema_version` (>= 1) from raw JSON."""
    if "schema_version" not in raw_data:
        raise MigrationError(
            "INVALID_SCHEMA_VERSION",
            "Save file is missing required 'schema_version' field.",
        )
    ver = raw_data["schema_version"]
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1:
        raise MigrationError(
            "INVALID_SCHEMA_VERSION",
            f"schema_version must be an integer >= 1 (got {ver!r}).",
        )
    return ver


class MigrationRegistry:
    """Registry of pure sequential `v -> v + 1` save migration steps."""

    def __init__(self) -> None:
        self._steps: dict[int, MigrationStep] = {}

    def register(self, from_version: int, to_version: int, fn: MigrationStep) -> None:
        """Register a single sequential step from `from_version` to `from_version + 1`."""
        if isinstance(from_version, bool) or not isinstance(from_version, int) or from_version < 1:
            raise ValueError("from_version must be an integer >= 1.")
        if isinstance(to_version, bool) or not isinstance(to_version, int) or to_version != from_version + 1:
            raise ValueError("to_version must equal from_version + 1.")
        if not callable(fn):
            raise TypeError("Migration step must be callable.")
        if from_version in self._steps:
            raise ValueError(f"Migration step from v{from_version} is already registered.")
        self._steps[from_version] = fn

    def has_step(self, from_version: int) -> bool:
        return from_version in self._steps

    def migrate(
        self,
        raw_data: Mapping[str, Any],
        *,
        target_version: int = balance.CURRENT_SCHEMA_VERSION,
        migration_timestamp: str | None = None,
    ) -> MigrationOutcome:
        """Run sequential pure migrations from `raw_data['schema_version']` to `target_version`."""
        if not isinstance(raw_data, Mapping):
            raise MigrationError("INVALID_SAVE_DATA", "Save payload must be a JSON object.")
        if isinstance(target_version, bool) or not isinstance(target_version, int) or target_version < 1:
            raise ValueError("target_version must be an integer >= 1.")

        start_version = validate_schema_version(raw_data)

        if start_version > target_version:
            raise MigrationError(
                "UNSUPPORTED_FUTURE_VERSION",
                (
                    f"Save schema_version {start_version} is newer than supported "
                    f"version {target_version}. Please update Local Legends."
                ),
            )

        current: dict[str, Any] = copy.deepcopy(dict(raw_data))
        if start_version == target_version:
            return MigrationOutcome(
                data=current,
                from_version=start_version,
                to_version=target_version,
                steps_applied=(),
            )

        applied: list[int] = []
        version = start_version
        while version < target_version:
            step_fn = self._steps.get(version)
            if step_fn is None:
                raise MigrationError(
                    "MISSING_MIGRATION_STEP",
                    f"No migration step registered for v{version} -> v{version + 1}.",
                )
            next_version = version + 1
            step_input = copy.deepcopy(current)
            try:
                sig = inspect.signature(step_fn)
                if "migration_timestamp" in sig.parameters:
                    migrated = step_fn(step_input, migration_timestamp=migration_timestamp)
                else:
                    migrated = step_fn(step_input)
            except Exception as exc:
                raise MigrationError(
                    "MIGRATION_STEP_FAILED",
                    f"Migration v{version} -> v{next_version} failed: {exc}",
                ) from exc

            if not isinstance(migrated, dict):
                raise MigrationError(
                    "INVALID_MIGRATION_OUTPUT",
                    f"Migration v{version} -> v{next_version} must return a dict.",
                )

            actual_ver = migrated.get("schema_version")
            if isinstance(actual_ver, bool) or actual_ver != next_version:
                raise MigrationError(
                    "INVALID_MIGRATION_OUTPUT",
                    (
                        f"Migration v{version} -> v{next_version} returned "
                        f"schema_version={actual_ver!r} (expected {next_version})."
                    ),
                )

            current = migrated
            applied.append(next_version)
            version = next_version

        return MigrationOutcome(
            data=current,
            from_version=start_version,
            to_version=target_version,
            steps_applied=tuple(applied),
        )


def migrate_v1_to_v2(
    data: dict[str, Any],
    *,
    migration_timestamp: str | None = None,
) -> dict[str, Any]:
    """Migrate a v1 save dict to v2 (HP Decay System).

    - Initializes every character's `hp` to full `balance.MAX_CHARACTER_HP` (100).
    - Sets `profile.last_activity` to `migration_timestamp` (falling back to
      `updated_at` / `created_at` only if no migration timestamp was supplied),
      preventing any retroactive inactivity decay on existing saves.
    - Bumps `schema_version` to 2.
    """
    characters = data.get("characters")
    if isinstance(characters, list):
        for char in characters:
            if isinstance(char, dict) and "hp" not in char:
                char["hp"] = balance.MAX_CHARACTER_HP

    if "last_activity" not in data or data["last_activity"] is None:
        fallback_ts = data.get("updated_at") or data.get("created_at")
        data["last_activity"] = migration_timestamp or fallback_ts

    data["schema_version"] = 2
    return data


DEFAULT_MIGRATION_REGISTRY = MigrationRegistry()
DEFAULT_MIGRATION_REGISTRY.register(1, 2, migrate_v1_to_v2)


__all__ = [
    "DEFAULT_MIGRATION_REGISTRY",
    "MigrationError",
    "MigrationOutcome",
    "MigrationRegistry",
    "MigrationStep",
    "migrate_v1_to_v2",
    "validate_schema_version",
]
