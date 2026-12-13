"""Deterministic plain-text MUD views, [Engine] truth footer, and fallback renderer.

Guarantees:
- Plain text / Markdown-safe output with ZERO ANSI escape codes by default.
- 100% read-only: never mutates `Profile` or `ActionResult`, never imports
  `storage/` or `hermes_adapter/`.
- `[Engine]` footer derives every number strictly from engine `ActionResult`
  and `Profile` data — never from LLM prose.
- Fallback renderer turns any `ActionResult` into a friendly, self-contained
  player response when a modest local model fails, times out, or is bypassed.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from local_legends.engine import balance
from local_legends.engine.commands import format_help_lines
from local_legends.engine.items import get_item
from local_legends.engine.models import ActionResult, Profile
from local_legends.engine.party import (
    can_recruit,
    get_active_character,
    profile_level,
    unlocked_slots_for_profile,
)
from local_legends.engine.progression import (
    equipped_xp_bonus_pct,
    xp_progress_in_current_level,
)
from local_legends.engine.quests import (
    count_bounties_on_utc_date,
    get_available_quests,
)
from local_legends.engine.quests_data import CORE_QUESTS, get_quest
from local_legends.engine.shop import list_shop

Clock = Callable[[], datetime]


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _utc_today(clock: Clock | None):
    now = (clock or _default_clock)()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return now.astimezone(timezone.utc).date()


def _next_unlock_threshold(current_profile_level: int) -> int | None:
    for threshold in balance.PARTY_UNLOCK_THRESHOLDS:
        if current_profile_level < threshold:
            return threshold
    return None


def _fmt_int(value: int) -> str:
    return f"{value:,}"


def render_status(profile: Profile, *, clock: Clock | None = None) -> str:
    """Render plain-text status summary for the player."""
    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    bounties_left = max(
        0, balance.MAX_DAILY_BOUNTIES - count_bounties_on_utc_date(profile, _utc_today(clock))
    )
    active = get_active_character(profile)

    if active is None:
        return "\n".join(
            [
                "=== Local Legends — Status ===",
                "Adventurer: None created yet",
                f"Profile Level: {p_level} | Party Slots: 0/{slots} | Gold: {_fmt_int(profile.gold)}g",
                f"Core Quests Completed: {len(profile.completed_quests)}/{len(CORE_QUESTS)} | Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}",
                f"Next: Run `{balance.COMMAND_NAMESPACE} create` to create your first adventurer.",
            ]
        )

    prog = xp_progress_in_current_level(active.xp)
    bonus_pct = equipped_xp_bonus_pct(profile, character_id=active.id)
    next_threshold = _next_unlock_threshold(p_level)
    unlock_note = (
        f"Next slot at Profile Lv {next_threshold}"
        if next_threshold is not None
        else "All 5 party slots unlocked"
    )
    active_q_count = len(profile.active_quests)

    return "\n".join(
        [
            "=== Local Legends — Status ===",
            f"Active: {active.name} ({active.ancestry} {active.character_class})",
            (
                f"Level: {prog.level} | XP: {_fmt_int(prog.xp_into_level)}/{_fmt_int(prog.xp_for_next)} "
                f"(Total: {_fmt_int(prog.total_xp)} XP, Gear Bonus: +{bonus_pct}%)"
            ),
            f"Profile Level: {p_level} ({unlock_note}) | Party: {len(profile.characters)}/{slots}",
            f"Gold: {_fmt_int(profile.gold)}g | Lifetime XP: {_fmt_int(profile.lifetime_xp)}",
            (
                f"Quests: {active_q_count} active, {len(profile.completed_quests)}/{len(CORE_QUESTS)} core done | "
                f"Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}"
            ),
        ]
    )


def render_sheet(profile: Profile, *, character_id: str | None = None) -> str:
    """Render detailed plain-text character sheet for active or specified character."""
    if character_id is None:
        target = get_active_character(profile)
    else:
        target = next((c for c in profile.characters if c.id == character_id), None)

    if target is None:
        return (
            "=== Character Sheet ===\n"
            f"No character found. Run `{balance.COMMAND_NAMESPACE} create` to begin."
        )

    prog = xp_progress_in_current_level(target.xp)
    bonus_pct = equipped_xp_bonus_pct(profile, character_id=target.id)
    is_active = target.id == profile.active_character_id

    app_parts: list[str] = []
    for attr in balance.APPEARANCE_FIELDS:
        val = getattr(target.appearance, attr)
        if val:
            label = attr.replace("_", " ")
            app_parts.append(f"{label}: {val}")
    appearance_line = ", ".join(app_parts) if app_parts else "Unspecified"

    gear_lines: list[str] = []
    for slot in balance.EQUIPMENT_SLOTS:
        item_id = getattr(target.equipped, slot)
        if item_id is None:
            gear_lines.append(f"  - {slot}: (empty)")
        else:
            item = get_item(item_id)
            if item is not None:
                gear_lines.append(
                    f"  - {slot}: {item.name} [{item.rarity}, +{item.xp_bonus_pct}% XP]"
                )
            else:
                gear_lines.append(f"  - {slot}: {item_id}")

    return "\n".join(
        [
            f"=== Character Sheet — {target.name} ===",
            f"ID: {target.id} | Status: {'ACTIVE' if is_active else 'Reserve'}",
            (
                f"Ancestry: {target.ancestry} | Class: {target.character_class} | "
                f"Gender: {target.gender or 'Unspecified'}"
            ),
            (
                f"Level: {prog.level} | XP: {_fmt_int(prog.xp_into_level)}/{_fmt_int(prog.xp_for_next)} "
                f"(Total: {_fmt_int(prog.total_xp)} XP, {_fmt_int(prog.xp_remaining)} to Lv {prog.level + 1})"
            ),
            f"Appearance: {appearance_line}",
            f"Equipped Gear (Total XP Bonus: +{bonus_pct}%, cap +{balance.MAX_EQUIPPED_XP_BONUS_PCT}%):",
            *gear_lines,
        ]
    )


def render_party(profile: Profile) -> str:
    """Render plain-text party roster and slot unlock status."""
    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    next_threshold = _next_unlock_threshold(p_level)

    lines = [
        "=== Party Roster ===",
        f"Profile Level: {p_level} | Slots Used: {len(profile.characters)}/{slots} (Max: {balance.MAX_PARTY_SIZE})",
    ]
    if not profile.characters:
        lines.append("No adventurers in your party yet.")
        lines.append(f"Tip: Run `{balance.COMMAND_NAMESPACE} create` to recruit your first hero.")
        return "\n".join(lines)

    for idx, char in enumerate(profile.characters, start=1):
        marker = "[ACTIVE]" if char.id == profile.active_character_id else "[Reserve]"
        lines.append(
            f"{idx}. {marker} {char.name} ({char.id}) — "
            f"Lv {char.level} {char.ancestry} {char.character_class} ({_fmt_int(char.xp)} XP)"
        )

    if can_recruit(profile):
        lines.append(
            f"Open slot available! Run `{balance.COMMAND_NAMESPACE} create` to recruit a new Level 1 member."
        )
    elif next_threshold is not None:
        lines.append(
            f"Reach Profile Level {next_threshold} to unlock Party Slot {slots + 1}."
        )
    else:
        lines.append("Party is at maximum capacity (5/5).")

    return "\n".join(lines)


def render_quests(
    profile: Profile,
    *,
    track: str | None = None,
    clock: Clock | None = None,
) -> str:
    """Render plain-text quest log showing active quests, available quests, and bounties."""
    bounties_left = max(
        0, balance.MAX_DAILY_BOUNTIES - count_bounties_on_utc_date(profile, _utc_today(clock))
    )
    available = get_available_quests(profile, track=track)
    avail_core = [q for q in available if not q.repeatable]
    avail_bounties = [q for q in available if q.repeatable]

    header = f"=== Quest Log (Track: {track}) ===" if track else "=== Quest Log ==="
    lines = [
        header,
        f"Core Completed: {len(profile.completed_quests)}/{len(CORE_QUESTS)} | Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}",
    ]

    lines.append("Active Quests:")
    if not profile.active_quests:
        lines.append("  (none)")
    else:
        for aq in profile.active_quests:
            q = get_quest(aq.quest_id)
            title = q.title if q is not None else aq.quest_id
            lines.append(f"  - {aq.quest_id}: {title}")

    lines.append(f"Available Core Quests ({len(avail_core)}):")
    if not avail_core:
        lines.append("  (none available in this view)")
    else:
        for q in avail_core[:10]:
            lines.append(
                f"  - {q.id} [{q.track}/{q.tier}] {q.title} (+{q.xp_reward} XP, +{q.gold_reward}g)"
            )
        if len(avail_core) > 10:
            lines.append(f"  ... and {len(avail_core) - 10} more (filter with `{balance.COMMAND_NAMESPACE} quests <track>`).")

    if avail_bounties:
        lines.append(f"Repeatable Lab Bounties ({len(avail_bounties)} — require unique --target):")
        for b in avail_bounties:
            lines.append(
                f"  - {b.id} [{b.tier}] {b.title} (+{b.xp_reward} XP, +{b.gold_reward}g)"
            )

    return "\n".join(lines)


def render_shop(profile: Profile, *, slot: str | None = None) -> str:
    """Render plain-text Quartermaster shop listings with ownership and affordability flags."""
    listings = list_shop(profile, slot=slot)
    char_names = {c.id: c.name for c in profile.characters}

    header = f"=== Quartermaster Shop (Slot: {slot}) ===" if slot else "=== Quartermaster Shop ==="
    lines = [
        header,
        f"Wallet: {_fmt_int(profile.gold)}g | V1 Shop is buy-only (unique items, one holder at a time).",
    ]

    for entry in listings:
        item = entry.item
        flags: list[str] = []
        if entry.owned:
            flags.append("OWNED")
            if entry.equipped_by_character_id is not None:
                holder = char_names.get(
                    entry.equipped_by_character_id, entry.equipped_by_character_id
                )
                flags.append(f"EQUIPPED:{holder}")
        else:
            if entry.can_buy:
                flags.append("AFFORDABLE")
            else:
                if entry.missing_prerequisites or not entry.min_profile_level_met:
                    flags.append("LOCKED")
                if not entry.affordable:
                    flags.append("NEED_GOLD")

        flag_str = " ".join(f"[{f}]" for f in flags)
        bonus_str = f"+{item.xp_bonus_pct}% XP" if item.xp_bonus_pct > 0 else "cosmetic"
        lines.append(
            f"  - {item.id} | {item.name} ({item.slot}, {item.rarity}, {bonus_str}) — "
            f"{_fmt_int(item.price)}g {flag_str}"
        )

    return "\n".join(lines)


def render_help() -> str:
    """Render plain-text help listing generated strictly from `COMMAND_SPECS`."""
    lines = [
        f"=== Local Legends Commands ({balance.COMMAND_NAMESPACE}) ===",
        *format_help_lines(),
    ]
    return "\n".join(lines)


def render_engine_footer(
    result: ActionResult,
    profile: Profile | None = None,
) -> str:
    """Render authoritative `[Engine]` footer strictly from engine `ActionResult` data."""
    if not result.ok:
        return f"[Engine] Blocked ({result.code}): {result.message}"

    data = result.data
    parts: list[str] = []

    if result.code in ("QUEST_COMPLETED", "BOUNTY_COMPLETED", "REWARD_AWARDED"):
        base_xp = data.get("base_xp")
        bonus_xp = data.get("bonus_xp", 0)
        effective_xp = data.get("effective_xp", data.get("xp_awarded"))
        gold_awarded = data.get("gold_awarded", 0)

        if isinstance(base_xp, int) and isinstance(bonus_xp, int) and bonus_xp > 0:
            parts.append(
                f"+{_fmt_int(effective_xp)} XP ({_fmt_int(base_xp)} base + {_fmt_int(bonus_xp)} gear)"
            )
        elif isinstance(effective_xp, int):
            parts.append(f"+{_fmt_int(effective_xp)} XP")

        if isinstance(gold_awarded, int):
            parts.append(f"+{_fmt_int(gold_awarded)}g")

        char_name = data.get("character_name")
        old_lvl = data.get("old_level")
        new_lvl = data.get("new_level")
        xp_into = data.get("xp_into_level")
        xp_next = data.get("xp_for_next")
        if char_name and isinstance(old_lvl, int) and isinstance(new_lvl, int):
            if new_lvl > old_lvl:
                lvl_str = f"{char_name} Lv {old_lvl}->{new_lvl}"
            else:
                lvl_str = f"{char_name} Lv {new_lvl}"
            if isinstance(xp_into, int) and isinstance(xp_next, int):
                lvl_str += f" ({_fmt_int(xp_into)}/{_fmt_int(xp_next)} XP)"
            parts.append(lvl_str)

        p_lvl = data.get("profile_level")
        u_slots = data.get("unlocked_slots")
        if isinstance(p_lvl, int) and isinstance(u_slots, int):
            parts.append(f"Profile Lv {p_lvl} (Slots: {u_slots}/{balance.MAX_PARTY_SIZE})")

        for ev in result.events:
            if ev.event_type == "PARTY_SLOT_UNLOCKED":
                parts.append(f"Slot {ev.data['slot_number']} UNLOCKED!")

        return "[Engine] " + " | ".join(parts)

    if result.code == "ITEM_PURCHASED":
        parts.append(f"Bought {data.get('item_name', data.get('item_id'))}")
        parts.append(f"-{_fmt_int(int(data.get('price_paid', 0)))}g")
        parts.append(f"Wallet: {_fmt_int(int(data.get('gold_remaining', 0)))}g")
        return "[Engine] " + " | ".join(parts)

    if result.code in ("ITEM_EQUIPPED", "ALREADY_EQUIPPED"):
        parts.append(
            f"Equipped {data.get('item_name', data.get('item_id'))} ({data.get('slot')})"
        )
        parts.append(f"Gear XP Bonus: +{int(data.get('equipped_xp_bonus_pct', 0))}%")
        return "[Engine] " + " | ".join(parts)

    if result.code == "ITEM_UNEQUIPPED":
        parts.append(f"Unequipped {data.get('slot')} ({data.get('removed_item_id')})")
        parts.append(f"Gear XP Bonus: +{int(data.get('equipped_xp_bonus_pct', 0))}%")
        return "[Engine] " + " | ".join(parts)

    if result.code == "CHARACTER_ADDED":
        parts.append(f"Recruited {data.get('character_name')} (Lv 1)")
        parts.append(
            f"Party {data.get('party_size')}/{data.get('unlocked_slots')} | "
            f"Profile Lv {data.get('profile_level')}"
        )
        return "[Engine] " + " | ".join(parts)

    if result.code in ("ACTIVE_CHARACTER_SWITCHED", "ALREADY_ACTIVE"):
        return f"[Engine] Active character: {data.get('active_character_name')}"

    if result.code == "QUEST_ACCEPTED":
        return f"[Engine] Accepted quest: {data.get('title')} ({data.get('quest_id')})"

    if result.code in ("SAVED", "LOADED", "MIGRATED_AND_LOADED", "RECOVERED_FROM_BACKUP"):
        return f"[Engine] {result.code}: {result.message}"

    if profile is not None:
        return f"[Engine] {result.code}: {result.message} | Profile Lv {profile_level(profile)}"
    return f"[Engine] {result.code}: {result.message}"


def _suggest_next_command(profile: Profile, result: ActionResult) -> str:
    if not profile.characters:
        return f"{balance.COMMAND_NAMESPACE} create --randomize"
    if result.code == "ITEM_PURCHASED" and result.data.get("item_id"):
        return f"{balance.COMMAND_NAMESPACE} equip {result.data['item_id']}"
    if can_recruit(profile):
        return f"{balance.COMMAND_NAMESPACE} create"
    if profile.active_quests:
        qid = profile.active_quests[0].quest_id
        return f'{balance.COMMAND_NAMESPACE} confirm-quest {qid} --note "Describe your local setup check"'
    available = get_available_quests(profile)
    non_bounty = [q for q in available if not q.repeatable]
    if non_bounty:
        return f"{balance.COMMAND_NAMESPACE} accept {non_bounty[0].id}"
    return f"{balance.COMMAND_NAMESPACE} quests"


def _compact_status_line(profile: Profile) -> str:
    active = get_active_character(profile)
    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    if active is None:
        return f"Status: No character yet | Profile Lv {p_level} | Gold: {_fmt_int(profile.gold)}g"
    prog = xp_progress_in_current_level(active.xp)
    return (
        f"Status: {active.name} Lv {prog.level} "
        f"({_fmt_int(prog.xp_into_level)}/{_fmt_int(prog.xp_for_next)} XP) | "
        f"Gold: {_fmt_int(profile.gold)}g | "
        f"Profile Lv {p_level} ({len(profile.characters)}/{slots} party)"
    )


def render_fallback_response(
    result: ActionResult,
    profile: Profile,
    *,
    clock: Clock | None = None,
) -> str:
    """Render a complete, friendly, self-contained response without any LLM narration."""
    # Direct rich views for read-only actions.
    if result.ok and result.code == "HELP":
        return render_help()
    if result.ok and result.code == "STATUS":
        return render_status(profile, clock=clock)
    if result.ok and result.code == "SHEET":
        char_data = result.data.get("character")
        cid = char_data.get("id") if isinstance(char_data, dict) else None
        return render_sheet(profile, character_id=cid)
    if result.ok and result.code == "PARTY":
        return render_party(profile)
    if result.ok and result.code == "QUESTS_LIST":
        return render_quests(profile, track=result.data.get("track"), clock=clock)
    if result.ok and result.code == "SHOP_LIST":
        return render_shop(profile, slot=result.data.get("slot"))

    # State-changing or error responses: what happened + [Engine] footer + status + next command.
    headline = result.message if result.ok else f"Could not complete that action: {result.message}"
    footer = render_engine_footer(result, profile=profile)
    status_line = _compact_status_line(profile)
    next_cmd = _suggest_next_command(profile, result)

    return "\n".join(
        [
            headline,
            footer,
            status_line,
            f"Suggested next command: `{next_cmd}`",
        ]
    )


__all__ = [
    "Clock",
    "render_engine_footer",
    "render_fallback_response",
    "render_help",
    "render_party",
    "render_quests",
    "render_sheet",
    "render_shop",
    "render_status",
]
