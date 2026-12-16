"""Single zero-trust dispatch boundary for all Local Legends engine actions.

`dispatch(profile, action, payload, caller_source, ...)` is the sole entry point
that the future Hermes adapter, LLM tools, and text command parser may invoke.

Guarantees:
- Enforces the full caller-source matrix directly in the dispatcher (never left
  solely to callees).
- Strictly validates action names and payloads via `engine.validation` before
  invoking any engine or storage handler.
- Transactional rollback: takes a deep-copy snapshot of `profile` before running
  any mutating action and restores `profile` byte-for-byte on any failure or
  unexpected exception.
- Uses `storage.save_store` ONLY through its public save/load/recover interface.
"""

from __future__ import annotations

import copy
import random
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

from local_legends.engine import balance
from local_legends.engine.character import (
    RANDOMIZE,
    SKIP,
    FieldDirective,
    build_character,
    randomize_character,
)
from local_legends.engine.health import (
    apply_hp_decay,
    health_state,
    hp_pct,
    is_fainted,
    is_tired,
    record_activity,
)
from local_legends.engine.models import ActionResult, EngineEvent, ModelValidationError, Profile
from local_legends.engine.party import (
    add_character,
    can_recruit,
    get_active_character,
    profile_level,
    switch_active_character,
    unlocked_slots_for_profile,
)
from local_legends.engine.progression import (
    equipped_xp_bonus_pct,
    xp_progress_in_current_level,
)
from local_legends.engine.quests import (
    accept_quest,
    complete_quest,
    get_available_quests,
)
from local_legends.engine.shop import (
    buy_item,
    equip_item,
    list_shop,
    unequip_slot,
    use_potion,
)
from local_legends.engine.validation import (
    ALLOWED_ACTIONS,
    validate_action_payload,
)
from local_legends.storage.save_store import (
    load_profile as store_load_profile,
    recover_from_backup as store_recover_from_backup,
    save_profile as store_save_profile,
)

Clock = Callable[[], datetime]

# Caller-source authorization matrix enforced directly in the dispatcher.
# Note: `complete_quest` has mode-specific rules enforced in `_check_caller_authorization`:
#   - structured_evidence / player_attestation -> player only
#   - automated_probe                          -> system only
#   - llm                                      -> ALWAYS rejected
ACTION_ALLOWED_CALLERS: Final[Mapping[str, frozenset[str]]] = {
    # Read-only actions
    "help": frozenset({"player", "llm", "system"}),
    "status": frozenset({"player", "llm", "system"}),
    "sheet": frozenset({"player", "llm", "system"}),
    "party": frozenset({"player", "llm", "system"}),
    "list_quests": frozenset({"player", "llm", "system"}),
    "list_shop": frozenset({"player", "llm", "system"}),
    # Conversational actions
    "create_character": frozenset({"player", "llm"}),
    "switch_character": frozenset({"player", "llm"}),
    "accept_quest": frozenset({"player", "llm"}),
    # Authority actions
    "complete_quest": frozenset({"player", "system"}),
    "buy_item": frozenset({"player"}),
    "equip_item": frozenset({"player"}),
    "unequip_slot": frozenset({"player"}),
    "use_potion": frozenset({"player"}),
    # System-only activity tracking (adapter hooks / command boundary only)
    "record_activity": frozenset({"system"}),
    # Persistence actions
    "save_profile": frozenset({"player", "system"}),
    "load_profile": frozenset({"player", "system"}),
    "recover_backup": frozenset({"player", "system"}),
}

_MUTATING_ACTIONS: Final[frozenset[str]] = frozenset(
    {
        "create_character",
        "switch_character",
        "accept_quest",
        "complete_quest",
        "buy_item",
        "equip_item",
        "unequip_slot",
        "use_potion",
        "record_activity",
        "load_profile",
        "recover_backup",
    }
)

_DECAY_CHECK_ACTIONS: Final[frozenset[str]] = frozenset(
    {
        "status",
        "sheet",
        "party",
        "list_quests",
        "list_shop",
        "create_character",
        "switch_character",
        "accept_quest",
        "complete_quest",
        "buy_item",
        "equip_item",
        "unequip_slot",
        "use_potion",
    }
)


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _now_utc_iso(clock: Clock | None) -> str:
    now = (clock or _default_clock)()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _snapshot_profile(profile: Profile) -> dict[str, Any]:
    return copy.deepcopy(profile.to_dict())


def _restore_profile_from_snapshot(profile: Profile, snapshot: Mapping[str, Any]) -> None:
    restored = Profile.from_dict(snapshot)
    _replace_profile_in_place(profile, restored)


def _replace_profile_in_place(target: Profile, source: Profile) -> None:
    target.schema_version = source.schema_version
    target.profile_id = source.profile_id
    target.created_at = source.created_at
    target.updated_at = source.updated_at
    target.last_activity = source.last_activity
    target.active_character_id = source.active_character_id
    target.gold = source.gold
    target.lifetime_xp = source.lifetime_xp
    target.unlocked_slots = source.unlocked_slots
    target.characters = source.characters
    target.inventory = source.inventory
    target.active_quests = source.active_quests
    target.completed_quests = source.completed_quests
    target.bounty_completions = source.bounty_completions
    target.preferences = source.preferences


def _check_caller_authorization(
    action: str,
    payload: Mapping[str, Any],
    caller_source: str,
) -> ActionResult | None:
    if not isinstance(caller_source, str) or caller_source not in balance.ALLOWED_CALLER_SOURCES:
        return ActionResult(
            ok=False,
            code="INVALID_CALLER_SOURCE",
            message=(
                f"Invalid caller_source {caller_source!r}. "
                f"Allowed: {', '.join(balance.ALLOWED_CALLER_SOURCES)}."
            ),
        )

    if action == "complete_quest":
        if caller_source == "llm":
            return ActionResult(
                ok=False,
                code="LLM_COMPLETION_FORBIDDEN",
                message=(
                    "The LLM cannot submit quest evidence, attest, or complete quests on "
                    "the player's behalf."
                ),
            )
        mode = payload.get("verification_mode")
        if mode in ("structured_evidence", "player_attestation") and caller_source != "player":
            return ActionResult(
                ok=False,
                code="CALLER_NOT_ALLOWED",
                message=f"complete_quest with {mode} requires caller_source='player'.",
            )
        if mode == "automated_probe" and caller_source != "system":
            return ActionResult(
                ok=False,
                code="CALLER_NOT_ALLOWED",
                message="complete_quest with automated_probe requires caller_source='system'.",
            )
        return None

    allowed = ACTION_ALLOWED_CALLERS[action]
    if caller_source not in allowed:
        if caller_source == "llm":
            return ActionResult(
                ok=False,
                code="LLM_ACTION_FORBIDDEN",
                message=f"Action '{action}' cannot be invoked by the LLM.",
                data={"allowed_callers": sorted(allowed)},
            )
        return ActionResult(
            ok=False,
            code="CALLER_NOT_ALLOWED",
            message=(
                f"Action '{action}' is not allowed for caller_source={caller_source!r}. "
                f"Allowed: {', '.join(sorted(allowed))}."
            ),
            data={"allowed_callers": sorted(allowed)},
        )
    return None


def _coerce_directive(value: Any) -> Any:
    if isinstance(value, str):
        low = value.strip().casefold()
        if low == "skip":
            return SKIP
        if low == "randomize":
            return RANDOMIZE
    return value


def _handle_help() -> ActionResult:
    # Lazily import COMMAND_SPECS format helper from commands to guarantee a single registry.
    from local_legends.engine.commands import format_help_lines

    lines = format_help_lines()
    return ActionResult(
        ok=True,
        code="HELP",
        message=f"Available {balance.COMMAND_NAMESPACE} commands ({len(lines)} total).",
        data={"commands": list(lines), "actions": list(ALLOWED_ACTIONS)},
    )


def _handle_status(profile: Profile) -> ActionResult:
    active = get_active_character(profile)
    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    fainted_ids = [c.id for c in profile.characters if is_fainted(c)]
    tired_ids = [c.id for c in profile.characters if is_tired(c)]
    if active is None:
        if not profile.characters:
            return ActionResult(
                ok=True,
                code="STATUS",
                message=(
                    f"No character created yet. Run '{balance.COMMAND_NAMESPACE} create' to begin."
                ),
                data={
                    "has_character": False,
                    "gold": profile.gold,
                    "lifetime_xp": profile.lifetime_xp,
                    "profile_level": p_level,
                    "party_size": 0,
                    "unlocked_slots": slots,
                    "active_quests": [q.quest_id for q in profile.active_quests],
                    "completed_quest_count": len(profile.completed_quests),
                    "fainted_character_ids": [],
                    "tired_character_ids": [],
                },
            )
        return ActionResult(
            ok=True,
            code="STATUS",
            message=(
                "No active character (your active hero fainted at 0 HP). "
                f"Switch to a conscious hero (`{balance.COMMAND_NAMESPACE} switch <id>`) "
                f"or revive (`{balance.COMMAND_NAMESPACE} heal <id>` or any local LLM interaction)."
            ),
            data={
                "has_character": True,
                "active_character_id": None,
                "active_character_name": None,
                "gold": profile.gold,
                "lifetime_xp": profile.lifetime_xp,
                "profile_level": p_level,
                "party_size": len(profile.characters),
                "unlocked_slots": slots,
                "can_recruit": can_recruit(profile),
                "active_quests": [q.quest_id for q in profile.active_quests],
                "completed_quest_count": len(profile.completed_quests),
                "fainted_character_ids": fainted_ids,
                "tired_character_ids": tired_ids,
            },
        )
    progress = xp_progress_in_current_level(active.xp)
    bonus_pct = equipped_xp_bonus_pct(profile, character_id=active.id)
    active_hp_pct = hp_pct(active)
    active_health = health_state(active)
    return ActionResult(
        ok=True,
        code="STATUS",
        message=(
            f"{active.name} ({active.ancestry} {active.character_class}) Lv {progress.level} "
            f"({progress.xp_into_level}/{progress.xp_for_next} XP) | "
            f"HP: {active.hp}/{balance.MAX_CHARACTER_HP} ({active_hp_pct}%"
            f"{', TIRED' if active_health == 'tired' else ''}) | Gold: {profile.gold}g | "
            f"Profile Lv {p_level} ({len(profile.characters)}/{slots} party)"
        ),
        data={
            "has_character": True,
            "active_character_id": active.id,
            "active_character_name": active.name,
            "character_level": progress.level,
            "character_xp": active.xp,
            "character_hp": active.hp,
            "character_max_hp": balance.MAX_CHARACTER_HP,
            "character_hp_pct": active_hp_pct,
            "character_health_state": active_health,
            "xp_into_level": progress.xp_into_level,
            "xp_for_next": progress.xp_for_next,
            "xp_remaining": progress.xp_remaining,
            "equipped_xp_bonus_pct": bonus_pct,
            "gold": profile.gold,
            "lifetime_xp": profile.lifetime_xp,
            "profile_level": p_level,
            "party_size": len(profile.characters),
            "unlocked_slots": slots,
            "can_recruit": can_recruit(profile),
            "active_quests": [q.quest_id for q in profile.active_quests],
            "completed_quest_count": len(profile.completed_quests),
            "fainted_character_ids": fainted_ids,
            "tired_character_ids": tired_ids,
        },
    )


def _handle_sheet(profile: Profile, payload: Mapping[str, Any]) -> ActionResult:
    char_id = payload.get("character_id")
    if char_id is None:
        target = get_active_character(profile)
        if target is None:
            if profile.characters:
                return ActionResult(
                    ok=False,
                    code="NO_ACTIVE_CHARACTER",
                    message=(
                        "No active character (your active hero may have fainted). "
                        f"Specify an ID (`{balance.COMMAND_NAMESPACE} sheet <character_id>`) "
                        f"or revive/switch first."
                    ),
                    data={"valid_character_ids": [c.id for c in profile.characters]},
                )
            return ActionResult(
                ok=False,
                code="NO_ACTIVE_CHARACTER",
                message="No active character found.",
            )
    else:
        target = next((c for c in profile.characters if c.id == char_id), None)
        if target is None:
            return ActionResult(
                ok=False,
                code="UNKNOWN_CHARACTER_ID",
                message=f"No party member found with ID {char_id!r}.",
                data={"valid_character_ids": [c.id for c in profile.characters]},
            )
    progress = xp_progress_in_current_level(target.xp)
    bonus_pct = equipped_xp_bonus_pct(profile, character_id=target.id)
    return ActionResult(
        ok=True,
        code="SHEET",
        message=f"Character sheet for {target.name} (Lv {progress.level}).",
        data={
            "character": target.to_dict(),
            "hp": target.hp,
            "max_hp": balance.MAX_CHARACTER_HP,
            "hp_pct": hp_pct(target),
            "health_state": health_state(target),
            "xp_into_level": progress.xp_into_level,
            "xp_for_next": progress.xp_for_next,
            "xp_remaining": progress.xp_remaining,
            "equipped_xp_bonus_pct": bonus_pct,
        },
    )


def _handle_party(profile: Profile) -> ActionResult:
    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    members = [
        {
            "id": c.id,
            "name": c.name,
            "class": c.character_class,
            "ancestry": c.ancestry,
            "level": c.level,
            "xp": c.xp,
            "hp": c.hp,
            "max_hp": balance.MAX_CHARACTER_HP,
            "hp_pct": hp_pct(c),
            "health_state": health_state(c),
            "is_active": c.id == profile.active_character_id,
        }
        for c in profile.characters
    ]
    return ActionResult(
        ok=True,
        code="PARTY",
        message=f"Party: {len(members)}/{slots} slots used | Profile Level {p_level}.",
        data={
            "members": members,
            "party_size": len(members),
            "unlocked_slots": slots,
            "max_party_size": balance.MAX_PARTY_SIZE,
            "profile_level": p_level,
            "can_recruit": can_recruit(profile),
            "active_character_id": profile.active_character_id,
        },
    )


def _handle_list_quests(profile: Profile, payload: Mapping[str, Any]) -> ActionResult:
    track = payload.get("track")
    available = get_available_quests(profile, track=track)
    entries = [
        {
            "id": q.id,
            "title": q.title,
            "track": q.track,
            "tier": q.tier,
            "xp_reward": q.xp_reward,
            "gold_reward": q.gold_reward,
            "repeatable": q.repeatable,
            "target_key_required": q.target_key_required,
            "verification_modes": list(q.verification_modes),
        }
        for q in available
    ]
    return ActionResult(
        ok=True,
        code="QUESTS_LIST",
        message=f"{len(entries)} available quest(s).",
        data={"quests": entries, "count": len(entries), "track": track},
    )


def _handle_list_shop(profile: Profile, payload: Mapping[str, Any]) -> ActionResult:
    slot = payload.get("slot")
    listings = list_shop(profile, slot=slot)
    entries = [
        {
            "id": entry.item.id,
            "name": entry.item.name,
            "slot": entry.item.slot,
            "rarity": entry.item.rarity,
            "price": entry.item.price,
            "xp_bonus_pct": entry.item.xp_bonus_pct,
            "owned": entry.owned,
            "equipped_by_character_id": entry.equipped_by_character_id,
            "affordable": entry.affordable,
            "can_buy": entry.can_buy,
            "missing_prerequisites": list(entry.missing_prerequisites),
            "min_profile_level": entry.item.min_profile_level,
        }
        for entry in listings
    ]
    return ActionResult(
        ok=True,
        code="SHOP_LIST",
        message=f"{len(entries)} Quartermaster item(s) | Gold: {profile.gold}g.",
        data={"items": entries, "count": len(entries), "gold": profile.gold, "slot": slot},
    )


def _handle_create_character(
    profile: Profile,
    payload: Mapping[str, Any],
    *,
    clock: Clock | None,
    rng: random.Random | None,
) -> ActionResult:
    iso_now = _now_utc_iso(clock)
    existing_names = [c.name for c in profile.characters]

    try:
        if payload.get("randomize") is True and len(payload) == 1:
            new_char = randomize_character(
                created_at=iso_now,
                existing_names=existing_names,
                rng=rng,
            )
        else:
            default_directive: FieldDirective = (
                RANDOMIZE if payload.get("randomize") is True else SKIP
            )
            raw_app = payload.get("appearance", default_directive)
            if isinstance(raw_app, Mapping):
                app_arg: Any = {k: _coerce_directive(v) for k, v in raw_app.items()}
            else:
                app_arg = _coerce_directive(raw_app)

            new_char = build_character(
                created_at=iso_now,
                name=_coerce_directive(payload.get("name", default_directive)),
                character_class=_coerce_directive(payload.get("class", default_directive)),
                gender=_coerce_directive(payload.get("gender", default_directive)),
                ancestry=_coerce_directive(payload.get("ancestry", default_directive)),
                appearance=app_arg,
                existing_names=existing_names,
                rng=rng,
            )
    except ModelValidationError as exc:
        return ActionResult(ok=False, code=exc.code, message=str(exc))

    return add_character(profile, new_char, updated_at=iso_now)


def _execute_validated_action(
    profile: Profile,
    action: str,
    payload: Mapping[str, Any],
    caller_source: str,
    *,
    clock: Clock | None,
    rng: random.Random | None,
    save_dir: Path | str | None,
) -> ActionResult:
    if action == "help":
        return _handle_help()
    if action == "status":
        return _handle_status(profile)
    if action == "sheet":
        return _handle_sheet(profile, payload)
    if action == "party":
        return _handle_party(profile)
    if action == "list_quests":
        return _handle_list_quests(profile, payload)
    if action == "list_shop":
        return _handle_list_shop(profile, payload)
    if action == "create_character":
        return _handle_create_character(profile, payload, clock=clock, rng=rng)
    if action == "switch_character":
        iso_now = _now_utc_iso(clock)
        return switch_active_character(profile, payload["character_id"], updated_at=iso_now)
    if action == "accept_quest":
        return accept_quest(profile, payload["quest_id"], clock=clock)
    if action == "complete_quest":
        return complete_quest(
            profile,
            payload["quest_id"],
            verification_mode=payload["verification_mode"],
            caller_source=caller_source,
            evidence=payload.get("evidence"),
            probe_result=payload.get("probe_result"),
            target_key=payload.get("target_key"),
            clock=clock,
        )
    if action == "buy_item":
        return buy_item(
            profile,
            payload["item_id"],
            caller_source=caller_source,
            clock=clock,
        )
    if action == "equip_item":
        return equip_item(
            profile,
            payload["item_id"],
            caller_source=caller_source,
            character_id=payload.get("character_id"),
            clock=clock,
        )
    if action == "unequip_slot":
        return unequip_slot(
            profile,
            payload["slot"],
            caller_source=caller_source,
            character_id=payload.get("character_id"),
            clock=clock,
        )
    if action == "use_potion":
        item_id = payload.get("item_id") or balance.POTION_ITEM_ID
        return use_potion(
            profile,
            item_id=item_id,
            character_id=payload.get("character_id"),
            caller_source=caller_source,
            clock=clock,
        )
    if action == "record_activity":
        return record_activity(
            profile,
            timestamp=payload["timestamp"],
            caller_source=caller_source,
        )

    effective_save_dir = payload.get("save_dir") if payload.get("save_dir") is not None else save_dir

    if action == "save_profile":
        save_res = store_save_profile(profile, save_dir=effective_save_dir)
        return ActionResult(
            ok=save_res.ok,
            code=save_res.code,
            message=save_res.message,
            data={
                "path": str(save_res.path) if save_res.path is not None else None,
                "backup_path": str(save_res.backup_path) if save_res.backup_path is not None else None,
            },
        )

    if action == "load_profile":
        load_res = store_load_profile(save_dir=effective_save_dir, clock=clock)
        if not load_res.ok or load_res.profile is None:
            return ActionResult(
                ok=False,
                code=load_res.code,
                message=load_res.message,
                data={"path": str(load_res.path) if load_res.path is not None else None},
            )
        _replace_profile_in_place(profile, load_res.profile)
        decay_events: tuple[EngineEvent, ...] = ()
        decay_applied = False
        if clock is not None and profile.characters:
            decay_res = apply_hp_decay(profile, now=clock())
            if decay_res.ok:
                decay_events = decay_res.events
                decay_applied = bool(decay_res.data.get("changed", False))
        return ActionResult(
            ok=True,
            code=load_res.code,
            message=load_res.message,
            events=decay_events,
            data={
                "path": str(load_res.path) if load_res.path is not None else None,
                "migrated_from": load_res.migrated_from,
                "reconciliations": list(load_res.reconciliations),
                "profile_id": profile.profile_id,
                "profile_level": profile_level(profile),
                "decay_applied": decay_applied,
            },
        )

    if action == "recover_backup":
        rec_res = store_recover_from_backup(save_dir=effective_save_dir)
        if not rec_res.ok or rec_res.profile is None:
            return ActionResult(
                ok=False,
                code=rec_res.code,
                message=rec_res.message,
                data={"path": str(rec_res.path) if rec_res.path is not None else None},
            )
        _replace_profile_in_place(profile, rec_res.profile)
        return ActionResult(
            ok=True,
            code=rec_res.code,
            message=rec_res.message,
            data={
                "path": str(rec_res.path) if rec_res.path is not None else None,
                "backup_path": str(rec_res.backup_path) if rec_res.backup_path is not None else None,
                "profile_id": profile.profile_id,
                "profile_level": profile_level(profile),
            },
        )

    return ActionResult(
        ok=False,
        code="UNKNOWN_ACTION",
        message=f"Unknown action {action!r}.",
    )


def dispatch(
    profile: Profile,
    action: str,
    payload: Mapping[str, Any],
    caller_source: str,
    *,
    clock: Clock | None = None,
    rng: random.Random | None = None,
    save_dir: Path | str | None = None,
) -> ActionResult:
    """Single zero-trust entry point for all Local Legends actions.

    Validates profile, action, caller_source authorization matrix, and strict
    payload schema before executing. Wraps mutating actions in a deep-copy
    transactional snapshot so ANY failure or exception leaves `profile`
    byte-for-byte unchanged.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    # 1. Validate caller_source syntax early.
    if not isinstance(caller_source, str) or caller_source not in balance.ALLOWED_CALLER_SOURCES:
        return ActionResult(
            ok=False,
            code="INVALID_CALLER_SOURCE",
            message=(
                f"Invalid caller_source {caller_source!r}. "
                f"Allowed: {', '.join(balance.ALLOWED_CALLER_SOURCES)}."
            ),
        )

    # 2. Validate action allowlist & strict payload schema (including nested forbidden keys).
    validated_payload, failure = validate_action_payload(action, payload)
    if failure is not None or validated_payload is None:
        assert failure is not None
        msg = f"{failure.message} {failure.hint}".strip() if failure.hint else failure.message
        return ActionResult(
            ok=False,
            code=failure.code,
            message=msg,
            data={"hint": failure.hint} if failure.hint else {},
        )

    # 3. Enforce dispatcher-level caller-source authorization matrix.
    auth_err = _check_caller_authorization(action, validated_payload, caller_source)
    if auth_err is not None:
        return auth_err

    # 4. Execute with transactional deep-copy rollback for all mutating actions.
    pre_decay_events: tuple[EngineEvent, ...] = ()
    if clock is not None and action in _DECAY_CHECK_ACTIONS and profile.characters:
        decay_check = apply_hp_decay(profile, now=clock())
        if decay_check.ok and decay_check.events:
            pre_decay_events = decay_check.events

    snapshot = _snapshot_profile(profile) if action in _MUTATING_ACTIONS else None
    try:
        result = _execute_validated_action(
            profile,
            action,
            validated_payload,
            caller_source,
            clock=clock,
            rng=rng,
            save_dir=save_dir,
        )
    except Exception as exc:
        if snapshot is not None:
            _restore_profile_from_snapshot(profile, snapshot)
        return ActionResult(
            ok=False,
            code="INTERNAL_ERROR",
            message=f"Action '{action}' aborted cleanly: {exc}",
        )

    if not result.ok and snapshot is not None:
        _restore_profile_from_snapshot(profile, snapshot)

    if pre_decay_events:
        return ActionResult(
            ok=result.ok,
            code=result.code,
            message=result.message,
            events=(*pre_decay_events, *result.events),
            data=dict(result.data),
        )

    return result


__all__ = [
    "ACTION_ALLOWED_CALLERS",
    "Clock",
    "dispatch",
]
