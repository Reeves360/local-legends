"""Pure XP curve math, gold conversion, and internal reward awarding.

All progression tuning constants (`XP_BASE`, `XP_STEP`, `GOLD_PER_XP`,
`PARTY_UNLOCK_THRESHOLDS`, `MAX_PARTY_SIZE`) live exclusively in
`local_legends.engine.balance`.

Export Boundary:
    Only pure read-only XP curve helpers are exported in `__all__`.
    `_award_quest_reward` is strictly engine-private and must NEVER be exported
    in any `__all__`, imported by `hermes_adapter/`, or exposed as an LLM tool.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from local_legends.engine import balance
from local_legends.engine.items import get_item
from local_legends.engine.models import ActionResult, EngineEvent, ModelValidationError, Profile
from local_legends.engine.party import (
    get_active_character,
    profile_level,
    unlocked_slots_for_level,
)


def _require_int_param(value: Any, *, field_name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ModelValidationError(
            f"{field_name} must be an integer.",
            code="INVALID_TYPE",
            field=field_name,
        )
    if value < minimum:
        raise ModelValidationError(
            f"{field_name} must be >= {minimum} (got {value}).",
            code="OUT_OF_RANGE",
            field=field_name,
        )
    return value


def _validate_optional_timestamp(updated_at: str | None) -> str | None:
    if updated_at is None:
        return None
    if not isinstance(updated_at, str) or not updated_at.strip():
        raise ValueError("updated_at must be a non-empty ISO-8601 timestamp string.")
    parsed = datetime.fromisoformat(updated_at)
    if parsed.tzinfo is None:
        raise ValueError("updated_at must include timezone info (e.g. 'Z' or '+00:00').")
    return updated_at


@dataclass(frozen=True, slots=True)
class LevelProgress:
    """Snapshot of a character's XP progress within their current level.

    Attributes:
        level: Current character level derived from `total_xp` (>= 1).
        xp_into_level: XP earned since reaching `level` (`0 <= xp_into_level < xp_for_next`).
        xp_for_next: Total XP span needed to advance from `level` to `level + 1`.
        xp_remaining: Additional XP needed to reach `level + 1` (`xp_for_next - xp_into_level`).
        total_xp: Total cumulative XP owned by the character.
    """

    level: int
    xp_into_level: int
    xp_for_next: int
    xp_remaining: int
    total_xp: int


def xp_for_next_level(level: int) -> int:
    """Return XP required to advance from `level` to `level + 1`.

    Uses `balance.XP_BASE + balance.XP_STEP * (level - 1)`.
    Raises `ModelValidationError` (a `ValueError` subclass) on non-integer,
    boolean, float, or `< 1` inputs.
    """
    lvl = _require_int_param(
        level,
        field_name="level",
        minimum=balance.STARTING_CHARACTER_LEVEL,
    )
    return balance.XP_BASE + balance.XP_STEP * (lvl - 1)


def cumulative_xp_for_level(level: int) -> int:
    """Return total cumulative XP required to reach `level` starting from Level 1.

    Closed-form sum of `xp_for_next_level(L)` for `L = 1 .. level - 1`:
        k = level - 1
        cumulative = k * XP_BASE + (XP_STEP * k * (k - 1)) // 2

    For the provisional constants (`XP_BASE = 100`, `XP_STEP = 10`), this
    evaluates to `5 * (level - 1) * (level + 18)`.
    """
    lvl = _require_int_param(
        level,
        field_name="level",
        minimum=balance.STARTING_CHARACTER_LEVEL,
    )
    k = lvl - 1
    return k * balance.XP_BASE + (balance.XP_STEP * k * (k - 1)) // 2


def level_for_xp(xp: int) -> int:
    """Return the exact character level for a cumulative `xp` amount by closed-form formula.

    Exact inverse of `cumulative_xp_for_level` with no level-by-level loop and
    no floating-point precision loss (uses arbitrary-precision `math.isqrt`):
        Solve S*k^2 + (2*B - S)*k - 2*xp <= 0 for largest integer k >= 0,
        then return level = 1 + k.

    There is no hard upper level cap.
    """
    total_xp = _require_int_param(xp, field_name="xp", minimum=0)
    base = balance.XP_BASE
    step = balance.XP_STEP

    if step == 0:
        return balance.STARTING_CHARACTER_LEVEL + (total_xp // base)

    linear_coeff = 2 * base - step
    discriminant = linear_coeff * linear_coeff + 8 * step * total_xp
    k = (math.isqrt(discriminant) - linear_coeff) // (2 * step)
    return balance.STARTING_CHARACTER_LEVEL + k


def xp_progress_in_current_level(xp: int) -> LevelProgress:
    """Compute XP earned within the current level and XP needed for the next level.

    Semantics:
        - `level`: `level_for_xp(xp)` (always >= 1).
        - `xp_into_level`: `xp - cumulative_xp_for_level(level)` — the XP earned
          strictly inside the current level, in `[0, xp_for_next - 1]`.
        - `xp_for_next`: `xp_for_next_level(level)` — total XP required to cross
          from `level` to `level + 1`.
        - `xp_remaining`: `xp_for_next - xp_into_level` — remaining XP needed to
          trigger the next level-up, in `[1, xp_for_next]`.
        - `total_xp`: the validated input `xp`.
    """
    total_xp = _require_int_param(xp, field_name="xp", minimum=0)
    current_level = level_for_xp(total_xp)
    level_floor = cumulative_xp_for_level(current_level)
    xp_into = total_xp - level_floor
    xp_needed = xp_for_next_level(current_level)
    return LevelProgress(
        level=current_level,
        xp_into_level=xp_into,
        xp_for_next=xp_needed,
        xp_remaining=xp_needed - xp_into,
        total_xp=total_xp,
    )


def equipped_xp_bonus_pct(
    profile: Profile,
    *,
    character_id: str | None = None,
) -> int:
    """Compute the deterministic capped XP bonus % for a character's equipped gear.

    Anti-exploit & integrity rules:
    - Applies strictly to the specified character (defaulting to the active character);
      inactive party members' equipped gear never contributes.
    - Ignores any unknown item ID or item not owned in `profile.inventory`.
    - Ignores any item placed in a mismatched slot (defends against tampered saves).
    - Deduplicates by `item_id` so the same item can never be counted twice.
    - Caps the total bonus at `balance.MAX_EQUIPPED_XP_BONUS_PCT`.
    """
    if not isinstance(profile, Profile):
        raise ModelValidationError(
            "profile must be a Profile instance.",
            code="INVALID_PROFILE",
            field="profile",
        )

    if character_id is None:
        target = get_active_character(profile)
    else:
        target = next((char for char in profile.characters if char.id == character_id), None)

    if target is None:
        return 0

    owned_ids = {entry.item_id for entry in profile.inventory if entry.quantity >= 1}
    seen_item_ids: set[str] = set()
    total_pct = 0

    for slot in balance.EQUIPMENT_SLOTS:
        item_id = getattr(target.equipped, slot)
        if item_id is None or item_id in seen_item_ids or item_id not in owned_ids:
            continue
        item = get_item(item_id)
        if item is None or item.slot != slot:
            continue
        seen_item_ids.add(item_id)
        total_pct += item.xp_bonus_pct

    return min(balance.MAX_EQUIPPED_XP_BONUS_PCT, total_pct)


def _apply_xp_bonus(base_xp: int, bonus_pct: int) -> int:
    """Apply integer XP percentage bonus using deterministic floor division.

    Formula: `base_xp + (base_xp * bonus_pct) // 100` (exact integer math,
    zero floating-point rounding drift).
    """
    if bonus_pct <= 0:
        return base_xp
    clamped = min(balance.MAX_EQUIPPED_XP_BONUS_PCT, bonus_pct)
    return base_xp + (base_xp * clamped) // 100


def _award_quest_reward(
    profile: Profile,
    xp_amount: int,
    *,
    updated_at: str | None = None,
) -> ActionResult:
    """Engine-private reward helper: award XP to active character and gold to profile.

    NEVER export this function in any `__all__`, NEVER import it in
    `hermes_adapter/`, and NEVER expose it as an LLM tool. Quest/bounty callers
    inside `engine/` must look up `xp_amount` strictly from `balance.QUEST_TIER_XP`.

    Gear bonus & gold rule:
        Reads the active character's deterministic `equipped_xp_bonus_pct(profile)`
        (capped at `balance.MAX_EQUIPPED_XP_BONUS_PCT`), computes
        `bonus_xp = (base_xp * bonus_pct) // 100` (integer floor division),
        and awards `effective_xp = base_xp + bonus_xp` to the active character.
        Gold does NOT compound on gear bonus XP: `gold_awarded` is ALWAYS
        calculated strictly from base quest XP (`base_xp * balance.GOLD_PER_XP`).

    Reconciliation rule:
        If the active character's stored `level` disagrees with `level_for_xp(xp)`,
        the XP-derived level always wins. The pre-award baseline level is
        reconciled to `level_for_xp(active.xp)` (emitting a `LEVEL_RECONCILED`
        event), and the post-award level is derived from `level_for_xp(new_xp)`.
        Inactive party members are never mutated.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    if isinstance(xp_amount, bool) or not isinstance(xp_amount, int) or xp_amount <= 0:
        return ActionResult(
            ok=False,
            code="INVALID_XP_AMOUNT",
            message="xp_amount must be a positive integer.",
        )

    try:
        validated_ts = _validate_optional_timestamp(updated_at)
    except ValueError as exc:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message=str(exc),
        )

    if not profile.characters:
        return ActionResult(
            ok=False,
            code="EMPTY_PARTY",
            message="Cannot award XP when the party has no characters.",
        )

    active = get_active_character(profile)
    if active is None:
        conscious = [c for c in profile.characters if c.hp > balance.HP_FAINTED_THRESHOLD]
        if conscious:
            hint = (
                f"Switch to a conscious party member (`{balance.COMMAND_NAMESPACE} switch {conscious[0].id}`) "
                "or revive your fainted hero first."
            )
        else:
            hint = (
                f"Revive a hero with `{balance.COMMAND_NAMESPACE} heal` or interact with your "
                "local LLM to restore the party to 100% HP."
            )
        return ActionResult(
            ok=False,
            code="NO_ACTIVE_CHARACTER",
            message=f"Cannot award XP without a conscious active character. {hint}",
        )

    if active.hp <= balance.HP_FAINTED_THRESHOLD:
        return ActionResult(
            ok=False,
            code="CHARACTER_FAINTED",
            message=(
                f"{active.name} has fainted (0/{balance.MAX_CHARACTER_HP} HP) and cannot earn XP. "
                f"Switch to a conscious party member or revive them with `{balance.COMMAND_NAMESPACE} heal {active.id}`."
            ),
            data={"character_id": active.id, "character_name": active.name, "hp": active.hp},
        )

    # All validation passed — compute deterministic deltas before committing.
    stored_level_before = active.level
    derived_level_before = level_for_xp(active.xp)
    reconciled = stored_level_before != derived_level_before

    inactive_level_sum = sum(
        char.level for char in profile.characters if char.id != active.id
    )
    old_profile_level = inactive_level_sum + derived_level_before

    bonus_pct = equipped_xp_bonus_pct(profile, character_id=active.id)
    effective_xp = _apply_xp_bonus(xp_amount, bonus_pct)
    bonus_xp = effective_xp - xp_amount

    new_xp = active.xp + effective_xp
    new_level = level_for_xp(new_xp)
    # Gold is strictly calculated on base quest XP — gear bonus XP grants no extra gold.
    gold_awarded = xp_amount * balance.GOLD_PER_XP

    # Commit mutations cleanly (only active character + profile wallet/lifetime totals).
    active.xp = new_xp
    active.level = new_level
    profile.gold += gold_awarded
    profile.lifetime_xp += effective_xp

    new_profile_level = profile_level(profile)
    new_unlocked_slots = unlocked_slots_for_level(new_profile_level)
    profile.unlocked_slots = new_unlocked_slots
    if validated_ts is not None:
        profile.updated_at = validated_ts

    events: list[EngineEvent] = []

    if reconciled:
        events.append(
            EngineEvent(
                event_type="LEVEL_RECONCILED",
                message=(
                    f"Reconciled {active.name}'s stored level {stored_level_before} "
                    f"to XP-derived level {derived_level_before}."
                ),
                data={
                    "character_id": active.id,
                    "character_name": active.name,
                    "stored_level": stored_level_before,
                    "derived_level": derived_level_before,
                },
            )
        )

    events.append(
        EngineEvent(
            event_type="REWARD_AWARDED",
            message=(
                f"{active.name} earned +{effective_xp} XP and +{gold_awarded} gold."
            ),
            data={
                "character_id": active.id,
                "character_name": active.name,
                "base_xp": xp_amount,
                "xp_bonus_pct": bonus_pct,
                "bonus_xp": bonus_xp,
                "effective_xp": effective_xp,
                "xp_awarded": effective_xp,
                "gold_awarded": gold_awarded,
                "character_xp": active.xp,
                "character_level": active.level,
                "profile_gold": profile.gold,
                "lifetime_xp": profile.lifetime_xp,
                "profile_level": new_profile_level,
                "unlocked_slots": new_unlocked_slots,
            },
        )
    )

    if new_level > derived_level_before:
        levels_gained = new_level - derived_level_before
        events.append(
            EngineEvent(
                event_type="LEVEL_UP",
                message=(
                    f"{active.name} reached Level {new_level} "
                    f"(+{levels_gained} level{'s' if levels_gained != 1 else ''})!"
                ),
                data={
                    "character_id": active.id,
                    "character_name": active.name,
                    "old_level": derived_level_before,
                    "new_level": new_level,
                    "levels_gained": levels_gained,
                },
            )
        )

    crossed_thresholds = [
        threshold
        for threshold in balance.PARTY_UNLOCK_THRESHOLDS
        if old_profile_level < threshold <= new_profile_level
    ]
    for threshold in crossed_thresholds:
        slot_number = unlocked_slots_for_level(threshold)
        events.append(
            EngineEvent(
                event_type="PARTY_SLOT_UNLOCKED",
                message=(
                    f"Profile Level {threshold} reached! Party Slot {slot_number} unlocked."
                ),
                data={
                    "threshold": threshold,
                    "slot_number": slot_number,
                    "profile_level": new_profile_level,
                    "unlocked_slots": new_unlocked_slots,
                },
            )
        )

    progress = xp_progress_in_current_level(active.xp)
    return ActionResult(
        ok=True,
        code="REWARD_AWARDED",
        message=f"Awarded +{effective_xp} XP and +{gold_awarded} gold to {active.name}.",
        events=tuple(events),
        data={
            "character_id": active.id,
            "character_name": active.name,
            "base_xp": xp_amount,
            "xp_bonus_pct": bonus_pct,
            "bonus_xp": bonus_xp,
            "effective_xp": effective_xp,
            "xp_awarded": effective_xp,
            "gold_awarded": gold_awarded,
            "old_level": derived_level_before,
            "new_level": new_level,
            "reconciled_from_level": stored_level_before if reconciled else None,
            "xp_into_level": progress.xp_into_level,
            "xp_for_next": progress.xp_for_next,
            "xp_remaining": progress.xp_remaining,
            "profile_gold": profile.gold,
            "lifetime_xp": profile.lifetime_xp,
            "profile_level": new_profile_level,
            "unlocked_slots": new_unlocked_slots,
            "thresholds_crossed": crossed_thresholds,
        },
    )


__all__ = [
    "LevelProgress",
    "cumulative_xp_for_level",
    "equipped_xp_bonus_pct",
    "level_for_xp",
    "xp_for_next_level",
    "xp_progress_in_current_level",
]
