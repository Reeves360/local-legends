"""Deterministic party roster, active-character switching, and slot unlock rules.

Unlocked party slots are ALWAYS derived from `profile_level(profile)` (the sum
of all party members' levels) and never trusted blindly from a stored
`profile.unlocked_slots` value.
"""

from __future__ import annotations

from datetime import datetime

from local_legends.engine import balance
from local_legends.engine.models import ActionResult, Character, EngineEvent, Profile


def _validate_optional_timestamp(updated_at: str | None) -> str | None:
    if updated_at is None:
        return None
    if not isinstance(updated_at, str) or not updated_at.strip():
        raise ValueError("updated_at must be a non-empty ISO-8601 timestamp string.")
    parsed = datetime.fromisoformat(updated_at)
    if parsed.tzinfo is None:
        raise ValueError("updated_at must include timezone info (e.g. 'Z' or '+00:00').")
    return updated_at


def profile_level(profile: Profile) -> int:
    """Return the player's Profile Level: the sum of all party members' levels."""
    return sum(char.level for char in profile.characters)


def unlocked_slots_for_level(total_profile_level: int) -> int:
    """Derive total unlocked party slots from a Profile Level.

    - Starts with 1 slot (Slot 1).
    - Unlocks 1 additional slot every `balance.PARTY_UNLOCK_INTERVAL` (25)
      Profile Levels (thresholds 25, 50, 75, 100).
    - Capped at `balance.MAX_PARTY_SIZE` (5).
    """
    if isinstance(total_profile_level, bool) or not isinstance(total_profile_level, int):
        raise TypeError("total_profile_level must be an integer.")
    if total_profile_level < 0:
        raise ValueError("total_profile_level must be non-negative.")

    unlocks = sum(
        1 for threshold in balance.PARTY_UNLOCK_THRESHOLDS if total_profile_level >= threshold
    )
    return min(balance.MAX_PARTY_SIZE, balance.STARTING_UNLOCKED_SLOTS + unlocks)


def unlocked_slots_for_profile(profile: Profile) -> int:
    """Derive unlocked party slots strictly from party member levels.

    Never trusts a potentially tampered or stale `profile.unlocked_slots` field.
    """
    return unlocked_slots_for_level(profile_level(profile))


def can_recruit(profile: Profile) -> bool:
    """Return True iff the party has at least one derived open party slot."""
    derived_slots = unlocked_slots_for_profile(profile)
    return len(profile.characters) < derived_slots


def get_active_character(profile: Profile) -> Character | None:
    """Return the currently active Character, or None if the party is empty."""
    if profile.active_character_id is None:
        return None
    for char in profile.characters:
        if char.id == profile.active_character_id:
            return char
    return None


def add_character(
    profile: Profile,
    character: Character,
    *,
    updated_at: str | None = None,
) -> ActionResult:
    """Recruit a newly created Level 1 (0 XP) character into an unlocked party slot.

    Validates every invariant before mutating `profile` so failed calls leave
    state completely unchanged.
    """
    if not isinstance(character, Character):
        return ActionResult(
            ok=False,
            code="INVALID_CHARACTER",
            message="Expected a valid Character instance.",
        )

    try:
        validated_ts = _validate_optional_timestamp(updated_at)
    except ValueError as exc:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message=str(exc),
        )

    # New recruits must always start at Level 1 with 0 XP.
    if (
        character.level != balance.STARTING_CHARACTER_LEVEL
        or character.xp != balance.STARTING_CHARACTER_XP
    ):
        return ActionResult(
            ok=False,
            code="INVALID_STARTING_STATE",
            message=(
                f"New party members must start at Level {balance.STARTING_CHARACTER_LEVEL} "
                f"with {balance.STARTING_CHARACTER_XP} XP."
            ),
        )

    current_count = len(profile.characters)
    if current_count >= balance.MAX_PARTY_SIZE:
        return ActionResult(
            ok=False,
            code="MAX_PARTY_REACHED",
            message=f"Party is already at the maximum size of {balance.MAX_PARTY_SIZE}.",
        )

    # Always derive unlocked slots from actual party levels — never trust stored value.
    derived_slots = unlocked_slots_for_profile(profile)
    if current_count >= derived_slots:
        next_threshold = (
            balance.PARTY_UNLOCK_THRESHOLDS[current_count - 1]
            if current_count - 1 < len(balance.PARTY_UNLOCK_THRESHOLDS)
            else None
        )
        hint = (
            f" Reach Profile Level {next_threshold} to unlock slot {current_count + 1}."
            if next_threshold is not None
            else ""
        )
        return ActionResult(
            ok=False,
            code="NO_UNLOCKED_SLOT",
            message=(
                f"No unlocked party slot available ({current_count}/{derived_slots} used)."
                f"{hint}"
            ),
            data={
                "party_size": current_count,
                "unlocked_slots": derived_slots,
                "profile_level": profile_level(profile),
            },
        )

    if any(existing.id == character.id for existing in profile.characters):
        return ActionResult(
            ok=False,
            code="DUPLICATE_CHARACTER_ID",
            message=f"Character ID {character.id!r} already exists in this party.",
        )

    normalized_new_name = character.name.strip().casefold()
    if any(existing.name.strip().casefold() == normalized_new_name for existing in profile.characters):
        return ActionResult(
            ok=False,
            code="DUPLICATE_NAME",
            message=f"Character name {character.name!r} is already used in this party.",
        )

    # Commit mutation cleanly.
    profile.characters.append(character)
    if profile.active_character_id is None:
        profile.active_character_id = character.id

    new_profile_level = profile_level(profile)
    reconciled_slots = unlocked_slots_for_level(new_profile_level)
    profile.unlocked_slots = reconciled_slots
    if validated_ts is not None:
        profile.updated_at = validated_ts

    event = EngineEvent(
        event_type="CHARACTER_ADDED",
        message=(
            f"{character.name} ({character.ancestry} {character.character_class}, "
            f"Level {character.level}) joined the party."
        ),
        data={
            "character_id": character.id,
            "character_name": character.name,
            "party_size": len(profile.characters),
            "profile_level": new_profile_level,
            "unlocked_slots": reconciled_slots,
            "active_character_id": profile.active_character_id,
        },
    )
    return ActionResult(
        ok=True,
        code="CHARACTER_ADDED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


def switch_active_character(
    profile: Profile,
    character_id: str,
    *,
    updated_at: str | None = None,
) -> ActionResult:
    """Switch the active party member who earns XP and levels."""
    if not isinstance(character_id, str) or not character_id.strip():
        return ActionResult(
            ok=False,
            code="INVALID_CHARACTER_ID",
            message="character_id must be a non-empty string.",
        )

    try:
        validated_ts = _validate_optional_timestamp(updated_at)
    except ValueError as exc:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message=str(exc),
        )

    target = next((char for char in profile.characters if char.id == character_id), None)
    if target is None:
        return ActionResult(
            ok=False,
            code="UNKNOWN_CHARACTER_ID",
            message=f"No party member found with ID {character_id!r}.",
            data={"valid_character_ids": [char.id for char in profile.characters]},
        )

    if target.hp <= balance.HP_FAINTED_THRESHOLD:
        return ActionResult(
            ok=False,
            code="CHARACTER_FAINTED",
            message=(
                f"{target.name} has fainted (0/{balance.MAX_CHARACTER_HP} HP) and cannot be "
                f"set as active. Revive them with `{balance.COMMAND_NAMESPACE} heal {target.id}` "
                "or interact with your local LLM to restore the party to 100% HP."
            ),
            data={"character_id": target.id, "character_name": target.name, "hp": target.hp},
        )

    if profile.active_character_id == target.id:
        return ActionResult(
            ok=True,
            code="ALREADY_ACTIVE",
            message=f"{target.name} is already the active character.",
            data={
                "active_character_id": target.id,
                "active_character_name": target.name,
            },
        )

    previous_id = profile.active_character_id
    profile.active_character_id = target.id
    if validated_ts is not None:
        profile.updated_at = validated_ts

    event = EngineEvent(
        event_type="ACTIVE_CHARACTER_SWITCHED",
        message=f"Switched active character to {target.name} (Level {target.level}).",
        data={
            "previous_character_id": previous_id,
            "active_character_id": target.id,
            "active_character_name": target.name,
        },
    )
    return ActionResult(
        ok=True,
        code="ACTIVE_CHARACTER_SWITCHED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


__all__ = [
    "add_character",
    "can_recruit",
    "get_active_character",
    "profile_level",
    "switch_active_character",
    "unlocked_slots_for_level",
    "unlocked_slots_for_profile",
]
