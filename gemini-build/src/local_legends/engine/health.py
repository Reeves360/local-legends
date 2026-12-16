"""Deterministic HP decay, party activity reset, and character health state helpers.

Rules (settled):
- HP is per character (`0 .. balance.MAX_CHARACTER_HP`), starting at 100%.
- Inactivity decay: every full `balance.HP_DECAY_INTERVAL_HOURS` (24h) with zero
  interaction with the local LLM stack reduces EVERY party member (active AND
  benched) by `balance.HP_DECAY_PCT_PER_INTERVAL` (10%) of max HP.
- Activity reset: ANY verified local-LLM interaction resets the ENTIRE party
  to 100% HP (`balance.MAX_CHARACTER_HP`) — no gradual heal rate.
- Tired state: `0 < hp <= balance.HP_TIRED_THRESHOLD_PCT`% of max HP (<= 40%).
- Fainted state: `hp == 0`. Fainted characters cannot be active and cannot earn XP.
  If the active character faints, `profile.active_character_id` is cleared (`None`)
  and an `ACTIVE_CHARACTER_FAINTED` event prompts the player to switch or revive.

Clock & Authority Guarantees:
- ZERO wall-clock reads anywhere in this module (no `datetime.now`, no `time.time`).
  Every timestamp must be explicitly injected by the caller.
- `record_activity` strictly requires `caller_source == "system"`; LLM callers
  can never set HP, timestamps, or trigger heals.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from local_legends.engine import balance
from local_legends.engine.models import ActionResult, Character, EngineEvent, Profile


def _parse_utc_iso(ts: str, *, field_name: str) -> datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO-8601 timestamp string.")
    parsed = datetime.fromisoformat(ts)
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include timezone info (e.g. 'Z' or '+00:00').")
    return parsed.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def hp_pct(character: Character) -> int:
    """Return integer HP percentage in `[0, 100]` for `character`."""
    return (character.hp * 100) // balance.MAX_CHARACTER_HP


def is_fainted(character: Character) -> bool:
    """Return True iff `character` has fainted (`hp <= 0`)."""
    return character.hp <= balance.HP_FAINTED_THRESHOLD


def is_tired(character: Character) -> bool:
    """Return True iff `character` is conscious and at or below the tired threshold (<= 40%)."""
    if is_fainted(character):
        return False
    tired_hp_cutoff = (balance.MAX_CHARACTER_HP * balance.HP_TIRED_THRESHOLD_PCT) // 100
    return character.hp <= tired_hp_cutoff


def health_state(character: Character) -> str:
    """Return `'fainted'`, `'tired'`, or `'healthy'` for `character`."""
    if is_fainted(character):
        return "fainted"
    if is_tired(character):
        return "tired"
    return "healthy"


def apply_hp_decay(profile: Profile, *, now: datetime) -> ActionResult:
    """Compute and apply deterministic inactivity HP decay to the entire party.

    Uses `profile.last_activity` and the explicitly injected timezone-aware `now`
    datetime (never reads system wall clock). Advances `profile.last_activity` by
    exactly `intervals * HP_DECAY_INTERVAL_HOURS` so re-calling is idempotent and
    fractional hours carry forward cleanly.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )
    if not isinstance(now, datetime) or now.tzinfo is None:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message="now must be a timezone-aware datetime.",
        )

    now_utc = now.astimezone(timezone.utc)
    base_ts = profile.last_activity or profile.updated_at
    try:
        last_utc = _parse_utc_iso(base_ts, field_name="profile.last_activity")
    except ValueError as exc:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message=str(exc),
        )

    elapsed_seconds = (now_utc - last_utc).total_seconds()
    interval_seconds = balance.HP_DECAY_INTERVAL_HOURS * 3600
    intervals = int(elapsed_seconds // interval_seconds) if elapsed_seconds > 0 else 0

    if intervals <= 0 or not profile.characters:
        return ActionResult(
            ok=True,
            code="NO_DECAY",
            message="No HP decay occurred.",
            data={
                "intervals": 0,
                "hours_inactive": 0,
                "decay_pct": 0,
                "hp_loss": 0,
                "changed": False,
                "active_character_fainted": False,
                "fainted_character_ids": [c.id for c in profile.characters if is_fainted(c)],
                "tired_character_ids": [c.id for c in profile.characters if is_tired(c)],
            },
        )

    hp_loss_per_interval = (
        balance.MAX_CHARACTER_HP * balance.HP_DECAY_PCT_PER_INTERVAL
    ) // 100
    total_hp_loss = intervals * hp_loss_per_interval
    hours_inactive = intervals * balance.HP_DECAY_INTERVAL_HOURS
    decay_pct = min(100, intervals * balance.HP_DECAY_PCT_PER_INTERVAL)

    any_changed = False
    newly_fainted_ids: list[str] = []
    active_id_before = profile.active_character_id
    active_fainted = False
    active_fainted_name: str | None = None

    for char in profile.characters:
        old_hp = char.hp
        new_hp = max(balance.HP_FAINTED_THRESHOLD, old_hp - total_hp_loss)
        if new_hp != old_hp:
            char.hp = new_hp
            any_changed = True
            if old_hp > balance.HP_FAINTED_THRESHOLD and new_hp == balance.HP_FAINTED_THRESHOLD:
                newly_fainted_ids.append(char.id)
        if char.id == active_id_before and is_fainted(char):
            active_fainted = True
            active_fainted_name = char.name

    # Advance last_activity by exact full intervals consumed (preserving partial hours).
    advanced_last = last_utc + timedelta(hours=hours_inactive)
    profile.last_activity = _format_utc_iso(advanced_last)
    if any_changed:
        profile.updated_at = _format_utc_iso(now_utc)

    events: list[EngineEvent] = []
    if any_changed:
        events.append(
            EngineEvent(
                event_type="PARTY_HP_DECAYED",
                message=f"Party HP -{decay_pct}% (no interaction for {hours_inactive}h)",
                data={
                    "intervals": intervals,
                    "hours_inactive": hours_inactive,
                    "decay_pct": decay_pct,
                    "hp_loss": total_hp_loss,
                    "newly_fainted_ids": newly_fainted_ids,
                    "fainted_character_ids": [c.id for c in profile.characters if is_fainted(c)],
                    "tired_character_ids": [c.id for c in profile.characters if is_tired(c)],
                },
            )
        )

    if active_fainted:
        profile.active_character_id = None
        conscious = [c for c in profile.characters if not is_fainted(c)]
        if conscious:
            switch_hint = (
                f"Switch to a conscious party member (`{balance.COMMAND_NAMESPACE} switch {conscious[0].id}`) "
                f"or revive {active_fainted_name} with `{balance.COMMAND_NAMESPACE} heal {active_id_before}` "
                "or any local LLM interaction."
            )
        else:
            switch_hint = (
                f"Revive {active_fainted_name} with a Recovery Potion "
                f"(`{balance.COMMAND_NAMESPACE} heal {active_id_before}`) or interact with your local LLM "
                "to restore the party to 100% HP."
            )
        events.append(
            EngineEvent(
                event_type="ACTIVE_CHARACTER_FAINTED",
                message=f"{active_fainted_name} fainted (0 HP) and can no longer be active. {switch_hint}",
                data={
                    "character_id": active_id_before,
                    "character_name": active_fainted_name,
                    "conscious_character_ids": [c.id for c in conscious],
                },
            )
        )

    return ActionResult(
        ok=True,
        code="PARTY_HP_DECAYED" if any_changed else "NO_DECAY",
        message=(
            f"Party HP -{decay_pct}% (no interaction for {hours_inactive}h)"
            if any_changed
            else "All party members were already at 0 HP."
        ),
        events=tuple(events),
        data={
            "intervals": intervals,
            "hours_inactive": hours_inactive,
            "decay_pct": decay_pct,
            "hp_loss": total_hp_loss,
            "changed": any_changed,
            "active_character_fainted": active_fainted,
            "fainted_character_ids": [c.id for c in profile.characters if is_fainted(c)],
            "tired_character_ids": [c.id for c in profile.characters if is_tired(c)],
        },
    )


def record_activity(
    profile: Profile,
    *,
    timestamp: str,
    caller_source: str,
) -> ActionResult:
    """Record verified local-LLM stack activity and reset the entire party to 100% HP.

    Strictly requires `caller_source == "system"`. Computes any elapsed inactivity
    decay up to `timestamp` first (preserving accurate decay events), then restores
    every party member to `balance.MAX_CHARACTER_HP` (100%) and updates
    `profile.last_activity`.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    if not isinstance(caller_source, str) or caller_source not in balance.ALLOWED_CALLER_SOURCES:
        return ActionResult(
            ok=False,
            code="INVALID_CALLER_SOURCE",
            message=(
                f"Invalid caller_source {caller_source!r}. "
                f"Allowed: {', '.join(balance.ALLOWED_CALLER_SOURCES)}."
            ),
        )
    if caller_source == "llm":
        return ActionResult(
            ok=False,
            code="LLM_ACTION_FORBIDDEN",
            message="The LLM cannot record activity timestamps or reset party HP.",
        )
    if caller_source != "system":
        return ActionResult(
            ok=False,
            code="CALLER_NOT_ALLOWED",
            message=f"record_activity requires caller_source='system' (got {caller_source!r}).",
        )

    try:
        now_utc = _parse_utc_iso(timestamp, field_name="timestamp")
    except ValueError as exc:
        return ActionResult(
            ok=False,
            code="INVALID_TIMESTAMP",
            message=str(exc),
        )

    previous_active_id = profile.active_character_id
    decay_res = apply_hp_decay(profile, now=now_utc)
    if not decay_res.ok:
        return decay_res

    events: list[EngineEvent] = list(decay_res.events)
    healed_ids: list[str] = []
    revived_ids: list[str] = []

    for char in profile.characters:
        if char.hp < balance.MAX_CHARACTER_HP:
            if is_fainted(char):
                revived_ids.append(char.id)
            char.hp = balance.MAX_CHARACTER_HP
            healed_ids.append(char.id)

    # If the party was revived and no active character is set, restore the previous active
    # character (if still present) or default to the first conscious party member.
    if profile.active_character_id is None and profile.characters:
        if previous_active_id and any(c.id == previous_active_id for c in profile.characters):
            profile.active_character_id = previous_active_id
        else:
            profile.active_character_id = profile.characters[0].id

    normalized_ts = _format_utc_iso(now_utc)
    current_last_ts = profile.last_activity or profile.updated_at
    try:
        current_last_dt = _parse_utc_iso(current_last_ts, field_name="profile.last_activity")
    except ValueError:
        current_last_dt = now_utc

    if now_utc >= current_last_dt:
        profile.last_activity = normalized_ts
    profile.updated_at = normalized_ts

    if healed_ids:
        events.append(
            EngineEvent(
                event_type="PARTY_HP_RESET",
                message="Party HP restored to 100% (local LLM activity recorded).",
                data={
                    "healed_character_ids": healed_ids,
                    "revived_character_ids": revived_ids,
                    "max_hp": balance.MAX_CHARACTER_HP,
                    "active_character_id": profile.active_character_id,
                },
            )
        )

    return ActionResult(
        ok=True,
        code="ACTIVITY_RECORDED",
        message=(
            "Activity recorded — entire party restored to 100% HP."
            if healed_ids
            else "Activity recorded — party is at 100% HP."
        ),
        events=tuple(events),
        data={
            "last_activity": profile.last_activity,
            "decay_applied": bool(decay_res.data.get("changed", False)),
            "decay_pct": int(decay_res.data.get("decay_pct", 0)),
            "hours_inactive": int(decay_res.data.get("hours_inactive", 0)),
            "hp_reset": bool(healed_ids),
            "healed_character_ids": healed_ids,
            "revived_character_ids": revived_ids,
        },
    )


__all__ = [
    "apply_hp_decay",
    "health_state",
    "hp_pct",
    "is_fainted",
    "is_tired",
    "record_activity",
]
