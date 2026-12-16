"""Compact authoritative state snapshot and Sage persona system prompt.

All snapshot and persona budgets (`MAX_SNAPSHOT_CHARS = 1200`,
`MAX_PERSONA_PROMPT_CHARS = 1800`) are provisional pending modest-model
playtesting in Milestone 10 (see `DECISIONS.md`).

Boundary Guarantees:
- 100% read-only: reads `engine` state and registries, never mutates `Profile`,
  never awards XP/gold, and never imports `storage/` or `hermes_adapter/`.
- Command list in Sage's prompt is generated directly from `engine.commands.COMMAND_SPECS`
  so it cannot drift from Milestone 7's registry and never invents Hermes APIs.
- Snapshots never include quest evidence text, filesystem/save paths, or secrets.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Final

from local_legends.engine import balance
from local_legends.engine.commands import COMMAND_SPECS
from local_legends.engine.health import hp_pct, is_fainted, is_tired
from local_legends.engine.items import get_item
from local_legends.engine.models import ActionResult, Profile
from local_legends.engine.party import (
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
from local_legends.engine.quests_data import CORE_QUESTS, QuestDefinition

Clock = Callable[[], datetime]

# Provisional character budgets for modest local models (revisit in Milestone 10).
MAX_SNAPSHOT_CHARS: Final[int] = 1200
MAX_PERSONA_PROMPT_CHARS: Final[int] = 1800
MAX_COMBINED_PROMPT_CHARS: Final[int] = 3000

_TIER_ORDER: Final[dict[str, int]] = {"tier_1": 1, "tier_2": 2, "tier_3": 3, "bounty": 4}
_AUTHORITY_SUBCOMMANDS: Final[tuple[str, ...]] = (
    "verify",
    "confirm-quest",
    "buy",
    "equip",
    "unequip",
    "heal",
)


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _utc_today(clock: Clock | None):
    now = (clock or _default_clock)()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return now.astimezone(timezone.utc).date()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3].rstrip() + "..."


def _sort_next_quests(quests: list[QuestDefinition]) -> list[QuestDefinition]:
    return sorted(
        quests,
        key=lambda q: (
            1 if q.repeatable else 0,
            _TIER_ORDER.get(q.tier, 99),
            q.track,
            q.id,
        ),
    )


def _format_equipped_summary(profile: Profile, char_id: str) -> str:
    target = next((c for c in profile.characters if c.id == char_id), None)
    if target is None:
        return "none"
    parts: list[str] = []
    for slot in balance.EQUIPMENT_SLOTS:
        item_id = getattr(target.equipped, slot)
        if item_id is None:
            continue
        item = get_item(item_id)
        label = _truncate(item.name if item is not None else item_id, 24)
        parts.append(f"{slot}:{label}")
    return ", ".join(parts) if parts else "none"


def build_state_snapshot(
    profile: Profile,
    *,
    clock: Clock | None = None,
    max_chars: int = MAX_SNAPSHOT_CHARS,
    max_next_quests: int = 4,
) -> str:
    """Build a deterministic, read-only state snapshot strictly within `max_chars`.

    Never mutates `profile` and never includes evidence text, save paths, or
    personal data beyond character details. Handles empty-party onboarding cleanly.
    """
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200.")
    if max_next_quests < 1 or max_next_quests > 5:
        raise ValueError("max_next_quests must be between 1 and 5.")

    today_utc = _utc_today(clock)
    bounties_done_today = count_bounties_on_utc_date(profile, today_utc)
    bounties_left = max(0, balance.MAX_DAILY_BOUNTIES - bounties_done_today)
    total_core = len(CORE_QUESTS)
    completed_core = len(profile.completed_quests)

    p_level = profile_level(profile)
    slots = unlocked_slots_for_profile(profile)
    active = get_active_character(profile)

    if active is None:
        if not profile.characters:
            lines = [
                "[LOCAL LEGENDS STATE]",
                "Status: ONBOARDING (no adventurer created yet)",
                f"Profile Lv: {p_level} | Party: 0/{slots} | Gold: {profile.gold}g",
                f"Core Quests: {completed_core}/{total_core} | Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}",
                f"Next Step: Help player create their first character via '{balance.COMMAND_NAMESPACE} create' (skip/randomize allowed).",
            ]
            return _clamp_snapshot("\n".join(lines), max_chars)
        fainted_names = ", ".join(_truncate(c.name, 16) for c in profile.characters if is_fainted(c))
        lines = [
            "[LOCAL LEGENDS STATE]",
            "Active: NONE (active hero FAINTED at 0% HP)",
            f"Fainted: {fainted_names or 'none'}",
            f"Profile Lv: {p_level} | Slots: {len(profile.characters)}/{slots} | Gold: {profile.gold}g",
            f"Progress: {completed_core}/{total_core} core quests | Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}",
            f"Next Step: Prompt player to switch (`{balance.COMMAND_NAMESPACE} switch <id>`) or revive (`{balance.COMMAND_NAMESPACE} heal <id>` or local LLM interaction).",
        ]
        return _clamp_snapshot("\n".join(lines), max_chars)

    progress = xp_progress_in_current_level(active.xp)
    bonus_pct = equipped_xp_bonus_pct(profile, character_id=active.id)
    active_hp_pct = hp_pct(active)
    hp_tag = " [TIRED]" if is_tired(active) else ""
    fainted_members = [_truncate(c.name, 16) for c in profile.characters if is_fainted(c)]

    active_name = _truncate(active.name, 24)
    roster_name_cap = 16 if len(profile.characters) >= 4 else 20
    roster_items = [
        (
            f"{_truncate(c.name, roster_name_cap)}{'*' if c.id == active.id else ''}"
            f"(Lv{c.level},{hp_pct(c)}%{'!' if is_fainted(c) else ''})"
        )
        for c in profile.characters
    ]

    gear_text = _format_equipped_summary(profile, active.id)

    active_q_ids = [q.quest_id for q in profile.active_quests]
    if len(active_q_ids) > 3:
        active_q_str = ", ".join(active_q_ids[:3]) + f" (+{len(active_q_ids) - 3} more)"
    elif active_q_ids:
        active_q_str = ", ".join(active_q_ids)
    else:
        active_q_str = "none"

    available = _sort_next_quests(get_available_quests(profile))
    non_bounty_avail = [q for q in available if not q.repeatable]
    pick_pool = non_bounty_avail if non_bounty_avail else available
    next_picks = pick_pool[:max_next_quests]
    next_str = (
        "; ".join(f"{q.id} [{q.track}/{q.tier}, +{q.xp_reward}xp]" for q in next_picks)
        if next_picks
        else "none"
    )

    lines = [
        "[LOCAL LEGENDS STATE]",
        (
            f"Active: {active_name} ({active.ancestry} {active.character_class}) "
            f"Lv {progress.level} ({progress.xp_into_level}/{progress.xp_for_next} XP) | "
            f"HP: {active_hp_pct}%{hp_tag}"
        ),
        (
            f"Profile Lv: {p_level} | Slots: {len(profile.characters)}/{slots} | "
            f"Gold: {profile.gold}g | Gear XP Bonus: +{bonus_pct}%"
        ),
        f"Party: {', '.join(roster_items)}",
        f"Equipped: {gear_text}",
        (
            f"Progress: {completed_core}/{total_core} core quests | "
            f"Daily Bounties Left: {bounties_left}/{balance.MAX_DAILY_BOUNTIES}"
        ),
        f"Active Quests: {active_q_str}",
        f"Suggested Next: {next_str}",
    ]
    if fainted_members:
        lines.insert(4, f"Fainted: {', '.join(fainted_members)}")
    return _clamp_snapshot("\n".join(lines), max_chars)


def _clamp_snapshot(text: str, max_chars: int) -> str:
    """Deterministically enforce hard character cap without ever overflowing."""
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def build_sage_system_prompt(*, concise_mode: bool = False) -> str:
    """Build Sage's compact system prompt using live commands from `COMMAND_SPECS`.

    Never invents Hermes APIs, tools, or commands outside Milestone 7's registry.
    """
    all_cmds = ", ".join(
        f"{balance.COMMAND_NAMESPACE} {name}" for name in COMMAND_SPECS.keys()
    )
    authority_cmds = ", ".join(
        f"{balance.COMMAND_NAMESPACE} {name}" for name in _AUTHORITY_SUBCOMMANDS
    )

    sections = [
        (
            "You are Sage, the Dungeon Master and local-LLM mentor for Local Legends. "
            "Tagline: 'The computer is your dungeon.' "
            "Be warm, encouraging, concise, and technically accurate about local LLMs."
        ),
        (
            "STRICT NON-AUTHORITY RULES:\n"
            "- Deterministic engine code owns all XP, gold, HP, levels, inventory, gear, quests, and saves.\n"
            "- NEVER invent, estimate, or override XP, gold, HP, levels, prices, or quest completions.\n"
            "- Quote numbers ONLY from the [LOCAL LEGENDS STATE] snapshot and [Engine] footer.\n"
            "- NEVER claim a quest was completed, an item was bought/equipped, or a character leveled/healed "
            "unless the engine result explicitly confirms it."
        ),
        (
            "PLAYER-CONFIRMED ACTIONS & COMMANDS:\n"
            f"- Guide players to real local-LLM tasks and exact commands. "
            f"Authority actions ({authority_cmds}) must be run and confirmed personally by the player.\n"
            f"- Valid commands (use ONLY these): {all_cmds}."
        ),
        (
            "HARNESS-AGNOSTIC TEACHING:\n"
            "- Ollama, LM Studio, llama.cpp, Jan, KoboldCpp, and similar runtimes are all valid.\n"
            "- Never require one specific product, a dedicated GPU, or mic/speaker hardware; "
            "modest CPU setups and offline audio files are always welcome."
        ),
    ]
    if concise_mode:
        sections.append("BREVITY: Keep replies under 4 short sentences.")

    prompt = "\n\n".join(sections)
    if len(prompt) > MAX_PERSONA_PROMPT_CHARS:  # pragma: no cover - guarded by unit tests
        raise ValueError(
            f"Sage persona prompt ({len(prompt)} chars) exceeded budget {MAX_PERSONA_PROMPT_CHARS}."
        )
    return prompt


def build_sage_context(
    profile: Profile,
    *,
    last_result: ActionResult | None = None,
    clock: Clock | None = None,
) -> str:
    """Assemble Sage's full turn context: persona prompt + compact state snapshot."""
    parts = [
        build_sage_system_prompt(concise_mode=profile.preferences.concise_mode),
        build_state_snapshot(profile, clock=clock),
    ]
    if last_result is not None:
        status_word = "OK" if last_result.ok else "REJECTED"
        parts.append(f"[LAST ENGINE RESULT] {status_word} ({last_result.code}): {last_result.message}")
    return "\n\n".join(parts)


__all__ = [
    "Clock",
    "MAX_COMBINED_PROMPT_CHARS",
    "MAX_PERSONA_PROMPT_CHARS",
    "MAX_SNAPSHOT_CHARS",
    "build_sage_context",
    "build_sage_system_prompt",
    "build_state_snapshot",
]
