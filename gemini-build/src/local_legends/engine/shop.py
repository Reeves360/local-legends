"""Deterministic Quartermaster Shop, inventory ownership, and per-character gear equipping.

Shared vs. Per-Character Ownership:
- `profile.gold` and `profile.inventory` are shared across the player's party.
- `character.equipped` (`weapon`, `trinket`, `cloak`, `title`) is per-character.
- All V1 items are unique (`quantity = 1`) and may be equipped by at most one
  party member at a time (`ITEM_EQUIPPED_BY_OTHER` prevents duplicate-equip
  stacking across party members).

Authority Guarantees:
- No function accepts a `price`, `gold`, `xp`, `level`, or `effect` parameter.
- `buy_item`, `equip_item`, and `unequip_slot` strictly require
  `caller_source == "player"`. `caller_source == "llm"` and `"system"` are
  rejected with structured errors and zero state mutation. `list_shop` stays
  readable by any caller.
- All prices and XP bonuses are resolved strictly from `items.ITEM_CATALOG`
  and `balance.py`.
- Failed operations leave `profile` completely unchanged; `profile.gold` can
  never become negative; spending gold never alters `xp`, `level`, or `lifetime_xp`.
- V1 is buy-only (no selling/refunds).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from local_legends.engine import balance
from local_legends.engine.items import ITEM_CATALOG, ItemDefinition, get_item
from local_legends.engine.models import (
    ActionResult,
    Character,
    EngineEvent,
    InventoryEntry,
    ModelValidationError,
    Profile,
)
from local_legends.engine.party import get_active_character, profile_level
from local_legends.engine.progression import equipped_xp_bonus_pct

Clock = Callable[[], datetime]


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _now_utc_iso(clock: Clock | None) -> str:
    current = (clock or _default_clock)()
    if not isinstance(current, datetime) or current.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return (
        current.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _find_equipped_holder(profile: Profile, item_id: str) -> Character | None:
    """Return the party member currently wearing `item_id`, or None."""
    for char in profile.characters:
        for slot in balance.EQUIPMENT_SLOTS:
            if getattr(char.equipped, slot) == item_id:
                return char
    return None


def _is_owned(profile: Profile, item_id: str) -> bool:
    return any(entry.item_id == item_id and entry.quantity >= 1 for entry in profile.inventory)


def _missing_item_prerequisites(profile: Profile, item: ItemDefinition) -> list[str]:
    return [
        quest_id
        for quest_id in item.required_quests
        if quest_id not in profile.completed_quests
    ]


def _resolve_target_character(
    profile: Profile, character_id: str | None
) -> tuple[Character | None, ActionResult | None]:
    if not profile.characters:
        return None, ActionResult(
            ok=False,
            code="EMPTY_PARTY",
            message="Cannot manage equipment when the party has no characters.",
        )
    if character_id is None:
        active = get_active_character(profile)
        if active is None:
            return None, ActionResult(
                ok=False,
                code="NO_ACTIVE_CHARACTER",
                message="No active character is selected.",
            )
        return active, None

    if not isinstance(character_id, str) or not character_id.strip():
        return None, ActionResult(
            ok=False,
            code="INVALID_CHARACTER_ID",
            message="character_id must be a non-empty string.",
        )

    target = next((char for char in profile.characters if char.id == character_id), None)
    if target is None:
        return None, ActionResult(
            ok=False,
            code="UNKNOWN_CHARACTER_ID",
            message=f"No party member found with ID {character_id!r}.",
            data={"valid_character_ids": [char.id for char in profile.characters]},
        )
    return target, None


@dataclass(frozen=True, slots=True)
class ShopListing:
    """Read-only view of a Quartermaster item relative to a player's profile."""

    item: ItemDefinition
    owned: bool
    equipped_by_character_id: str | None
    affordable: bool
    missing_prerequisites: tuple[str, ...]
    min_profile_level_met: bool
    can_buy: bool


def list_shop(profile: Profile, *, slot: str | None = None) -> list[ShopListing]:
    """Return deterministic Quartermaster shop listings for `profile`."""
    if not isinstance(profile, Profile):
        raise ModelValidationError(
            "profile must be a Profile instance.",
            code="INVALID_PROFILE",
            field="profile",
        )
    if slot is not None:
        if not isinstance(slot, str) or slot not in balance.EQUIPMENT_SLOTS:
            raise ModelValidationError(
                f"Invalid slot {slot!r}. Allowed: {', '.join(balance.EQUIPMENT_SLOTS)}.",
                code="INVALID_SLOT",
                field="slot",
            )

    current_pl = profile_level(profile)
    listings: list[ShopListing] = []
    for item in ITEM_CATALOG:
        if slot is not None and item.slot != slot:
            continue
        owned = _is_owned(profile, item.id)
        holder = _find_equipped_holder(profile, item.id)
        missing_prereqs = tuple(_missing_item_prerequisites(profile, item))
        level_met = current_pl >= item.min_profile_level
        affordable = profile.gold >= item.price
        can_buy = (
            (not (item.unique and owned))
            and not missing_prereqs
            and level_met
            and affordable
        )
        listings.append(
            ShopListing(
                item=item,
                owned=owned,
                equipped_by_character_id=holder.id if holder is not None else None,
                affordable=affordable,
                missing_prerequisites=missing_prereqs,
                min_profile_level_met=level_met,
                can_buy=can_buy,
            )
        )
    return listings


def _require_player_caller(caller_source: str, *, action: str) -> ActionResult | None:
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
            message=f"The LLM cannot invoke {action}; only the player may spend gold or change gear.",
        )
    if caller_source != "player":
        return ActionResult(
            ok=False,
            code="CALLER_NOT_ALLOWED",
            message=f"{action} requires caller_source='player' (got {caller_source!r}).",
        )
    return None


def buy_item(
    profile: Profile,
    item_id: str,
    *,
    caller_source: str,
    clock: Clock | None = None,
) -> ActionResult:
    """Purchase a catalog item into the shared profile inventory.

    Requires `caller_source == "player"`. Price is resolved strictly from
    `balance.ITEM_RARITY_PRICES`. Validates completely before mutating state so
    failed purchases mutate nothing and `profile.gold` can never become negative.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    caller_err = _require_player_caller(caller_source, action="buy_item")
    if caller_err is not None:
        return caller_err

    if not isinstance(item_id, str) or not item_id.strip():
        return ActionResult(
            ok=False,
            code="UNKNOWN_ITEM_ID",
            message="item_id must be a non-empty string.",
        )

    item = get_item(item_id)
    if item is None:
        return ActionResult(
            ok=False,
            code="UNKNOWN_ITEM_ID",
            message=f"Unknown item ID {item_id!r}.",
        )

    if item.unique and _is_owned(profile, item.id):
        return ActionResult(
            ok=False,
            code="ALREADY_OWNED",
            message=f"Item {item.name!r} ({item.id}) is unique and already owned.",
        )

    missing_prereqs = _missing_item_prerequisites(profile, item)
    if missing_prereqs:
        return ActionResult(
            ok=False,
            code="PREREQUISITE_NOT_MET",
            message=(
                f"Item {item.name!r} requires completing: {', '.join(missing_prereqs)}."
            ),
            data={"missing_prerequisites": missing_prereqs},
        )

    current_pl = profile_level(profile)
    if current_pl < item.min_profile_level:
        return ActionResult(
            ok=False,
            code="LEVEL_REQUIREMENT_NOT_MET",
            message=(
                f"Item {item.name!r} requires Profile Level {item.min_profile_level} "
                f"(current: {current_pl})."
            ),
            data={
                "required_profile_level": item.min_profile_level,
                "current_profile_level": current_pl,
            },
        )

    price = item.price
    if profile.gold < price:
        return ActionResult(
            ok=False,
            code="INSUFFICIENT_GOLD",
            message=(
                f"Insufficient gold to buy {item.name!r}: costs {price}g, "
                f"wallet has {profile.gold}g."
            ),
            data={"price": price, "gold": profile.gold, "shortfall": price - profile.gold},
        )

    try:
        iso_now = _now_utc_iso(clock)
    except ValueError as exc:
        return ActionResult(ok=False, code="INVALID_CLOCK", message=str(exc))

    # Commit purchase cleanly (gold deducted, inventory updated; XP & level untouched).
    profile.gold -= price
    profile.inventory.append(
        InventoryEntry(item_id=item.id, quantity=1, acquired_at=iso_now)
    )
    profile.updated_at = iso_now

    event = EngineEvent(
        event_type="ITEM_PURCHASED",
        message=f"Purchased {item.name} ({item.rarity} {item.slot}) for {price} gold.",
        data={
            "item_id": item.id,
            "item_name": item.name,
            "slot": item.slot,
            "rarity": item.rarity,
            "price_paid": price,
            "xp_bonus_pct": item.xp_bonus_pct,
            "gold_remaining": profile.gold,
        },
    )
    return ActionResult(
        ok=True,
        code="ITEM_PURCHASED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


def equip_item(
    profile: Profile,
    item_id: str,
    *,
    caller_source: str,
    character_id: str | None = None,
    clock: Clock | None = None,
) -> ActionResult:
    """Equip an owned item onto the active (or specified) character's matching slot.

    Requires `caller_source == "player"`. Enforces single-holder exclusivity
    across party members: if another party member currently has the unique item
    equipped, returns `ITEM_EQUIPPED_BY_OTHER`.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    caller_err = _require_player_caller(caller_source, action="equip_item")
    if caller_err is not None:
        return caller_err

    target, err = _resolve_target_character(profile, character_id)
    if err is not None:
        return err
    assert target is not None

    if not isinstance(item_id, str) or not item_id.strip():
        return ActionResult(
            ok=False,
            code="UNKNOWN_ITEM_ID",
            message="item_id must be a non-empty string.",
        )

    item = get_item(item_id)
    if item is None:
        return ActionResult(
            ok=False,
            code="UNKNOWN_ITEM_ID",
            message=f"Unknown item ID {item_id!r}.",
        )

    if not _is_owned(profile, item.id):
        return ActionResult(
            ok=False,
            code="ITEM_NOT_OWNED",
            message=f"You do not own {item.name!r} ({item.id}).",
        )

    current_in_slot = getattr(target.equipped, item.slot)
    if current_in_slot == item.id:
        return ActionResult(
            ok=True,
            code="ALREADY_EQUIPPED",
            message=f"{target.name} already has {item.name} equipped.",
            data={
                "character_id": target.id,
                "item_id": item.id,
                "slot": item.slot,
                "equipped_xp_bonus_pct": equipped_xp_bonus_pct(
                    profile, character_id=target.id
                ),
            },
        )

    holder = _find_equipped_holder(profile, item.id)
    if holder is not None and holder.id != target.id:
        return ActionResult(
            ok=False,
            code="ITEM_EQUIPPED_BY_OTHER",
            message=(
                f"{item.name} is currently equipped by {holder.name}. "
                f"Unequip it from {holder.name} first."
            ),
            data={
                "item_id": item.id,
                "equipped_by_character_id": holder.id,
                "equipped_by_character_name": holder.name,
            },
        )

    try:
        iso_now = _now_utc_iso(clock)
    except ValueError as exc:
        return ActionResult(ok=False, code="INVALID_CLOCK", message=str(exc))

    setattr(target.equipped, item.slot, item.id)
    profile.updated_at = iso_now
    new_bonus_pct = equipped_xp_bonus_pct(profile, character_id=target.id)

    event = EngineEvent(
        event_type="ITEM_EQUIPPED",
        message=f"{target.name} equipped {item.name} in {item.slot} slot.",
        data={
            "character_id": target.id,
            "character_name": target.name,
            "item_id": item.id,
            "item_name": item.name,
            "slot": item.slot,
            "previous_item_id": current_in_slot,
            "equipped_xp_bonus_pct": new_bonus_pct,
        },
    )
    return ActionResult(
        ok=True,
        code="ITEM_EQUIPPED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


def unequip_slot(
    profile: Profile,
    slot: str,
    *,
    caller_source: str,
    character_id: str | None = None,
    clock: Clock | None = None,
) -> ActionResult:
    """Unequip whatever item is in `slot` on the active (or specified) character.

    Requires `caller_source == "player"`.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    caller_err = _require_player_caller(caller_source, action="unequip_slot")
    if caller_err is not None:
        return caller_err

    target, err = _resolve_target_character(profile, character_id)
    if err is not None:
        return err
    assert target is not None

    if not isinstance(slot, str) or slot not in balance.EQUIPMENT_SLOTS:
        return ActionResult(
            ok=False,
            code="INVALID_SLOT",
            message=(
                f"Invalid slot {slot!r}. Allowed: {', '.join(balance.EQUIPMENT_SLOTS)}."
            ),
        )

    previous_item_id = getattr(target.equipped, slot)
    if previous_item_id is None:
        return ActionResult(
            ok=False,
            code="SLOT_ALREADY_EMPTY",
            message=f"{target.name}'s {slot} slot is already empty.",
        )

    try:
        iso_now = _now_utc_iso(clock)
    except ValueError as exc:
        return ActionResult(ok=False, code="INVALID_CLOCK", message=str(exc))

    setattr(target.equipped, slot, None)
    profile.updated_at = iso_now
    new_bonus_pct = equipped_xp_bonus_pct(profile, character_id=target.id)

    event = EngineEvent(
        event_type="ITEM_UNEQUIPPED",
        message=f"{target.name} unequipped {previous_item_id} from {slot} slot.",
        data={
            "character_id": target.id,
            "character_name": target.name,
            "slot": slot,
            "removed_item_id": previous_item_id,
            "equipped_xp_bonus_pct": new_bonus_pct,
        },
    )
    return ActionResult(
        ok=True,
        code="ITEM_UNEQUIPPED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


__all__ = [
    "ShopListing",
    "buy_item",
    "equip_item",
    "list_shop",
    "unequip_slot",
]
