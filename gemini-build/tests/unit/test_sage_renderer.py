"""Unit & golden/snapshot tests for Milestone 8 Task 8.2 — deterministic MUD renderer."""

from __future__ import annotations

import copy
import random
from datetime import datetime, timezone

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.commands import COMMAND_SPECS, execute_command
from local_legends.engine.models import (
    ActionResult,
    ActiveQuest,
    Character,
    CompletedQuestRecord,
    EngineEvent,
    InventoryEntry,
    Profile,
)
from local_legends.engine.party import add_character
from local_legends.engine.progression import cumulative_xp_for_level
from local_legends.sage.renderer import (
    render_engine_footer,
    render_fallback_response,
    render_help,
    render_party,
    render_quests,
    render_sheet,
    render_shop,
    render_status,
)

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def _empty_profile() -> Profile:
    return Profile(profile_id="prof_empty", created_at=T0_ISO, updated_at=T0_ISO)


def _mid_game_profile() -> Profile:
    prof = Profile(profile_id="prof_mid", created_at=T0_ISO, updated_at=T0_ISO)
    c1 = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class="artificer",
        gender="female",
        ancestry="elf",
        appearance={"height": "tall", "hair": "silver braided"},
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    prof.characters[0].xp = 450
    prof.characters[0].level = 4
    prof.lifetime_xp = 450
    prof.gold = 1200
    prof.inventory.append(
        InventoryEntry(item_id="item_rusty_compiler_staff", quantity=1, acquired_at=T0_ISO)
    )
    prof.characters[0].equipped.weapon = "item_rusty_compiler_staff"
    prof.active_quests.append(ActiveQuest(quest_id="forge_install_harness", started_at=T0_ISO))
    prof.completed_quests["forge_hardware_recon"] = CompletedQuestRecord(
        completed_at=T0_ISO,
        character_id="c1",
        verification_mode="structured_evidence",
        base_xp=100,
        bonus_xp=0,
        effective_xp=100,
        gold_awarded=300,
    )
    return prof


def _full_party_long_names_profile() -> Profile:
    xp25 = cumulative_xp_for_level(25)
    chars: list[Character] = []
    for i in range(1, 6):
        name = f"LegendHero{i}_" + ("Q" * (balance.MAX_NAME_LENGTH - len(f"LegendHero{i}_")))
        chars.append(
            Character(
                id=f"c{i}",
                name=name,
                character_class=balance.ALLOWED_CLASSES[i % len(balance.ALLOWED_CLASSES)],
                ancestry=balance.ALLOWED_ANCESTRIES[i],
                xp=xp25,
                level=25,
                created_at=T0_ISO,
            )
        )
    return Profile(
        profile_id="prof_full",
        created_at=T0_ISO,
        updated_at=T0_ISO,
        active_character_id="c1",
        gold=999_999_999,
        lifetime_xp=50_000_000,
        unlocked_slots=5,
        characters=chars,
    )


def _assert_plain_text_no_ansi(text: str) -> None:
    assert isinstance(text, str) and text.strip()
    assert "\x1b" not in text


def test_golden_views_for_empty_mid_game_and_full_party_no_ansi_and_read_only() -> None:
    for label, prof in (
        ("empty", _empty_profile()),
        ("mid", _mid_game_profile()),
        ("full", _full_party_long_names_profile()),
    ):
        before = copy.deepcopy(prof)
        views = {
            "status": render_status(prof, clock=_clock),
            "sheet": render_sheet(prof),
            "party": render_party(prof),
            "quests": render_quests(prof, clock=_clock),
            "shop": render_shop(prof),
            "help": render_help(),
        }
        for view_name, rendered in views.items():
            _assert_plain_text_no_ansi(rendered)
        assert prof == before, f"Renderer mutated profile in {label} state"

    # Golden assertions: empty party
    empty_status = render_status(_empty_profile(), clock=_clock)
    assert "=== Local Legends — Status ===" in empty_status
    assert "None created yet" in empty_status
    assert "/legends create" in empty_status

    # Golden assertions: mid-game
    mid = _mid_game_profile()
    mid_sheet = render_sheet(mid)
    assert "=== Character Sheet — Lyra ===" in mid_sheet
    assert "height: tall, hair: silver braided" in mid_sheet
    assert "Rusty Compiler Staff" in mid_sheet
    assert "120/130" in mid_sheet

    mid_shop = render_shop(mid, slot="weapon")
    assert "[OWNED] [EQUIPPED:Lyra]" in mid_shop
    assert "[LOCKED]" in mid_shop

    mid_quests = render_quests(mid, clock=_clock)
    assert "forge_install_harness" in mid_quests
    assert "Repeatable Lab Bounties (4" in mid_quests

    # Golden assertions: full party with 40-char names and huge formatted numbers
    full = _full_party_long_names_profile()
    full_status = render_status(full, clock=_clock)
    assert "999,999,999g" in full_status
    assert "All 5 party slots unlocked" in full_status
    full_party = render_party(full)
    assert "Slots Used: 5/5" in full_party
    assert "Party is at maximum capacity (5/5)." in full_party

    # Help output covers every registered command.
    help_text = render_help()
    for name in COMMAND_SPECS:
        assert f"/legends {name}" in help_text


def test_engine_footer_formats_geared_xp_breakdown_unboosted_gold_and_slot_unlock() -> None:
    # Geared quest completion with level-up and Party Slot 2 unlock.
    res = ActionResult(
        ok=True,
        code="QUEST_COMPLETED",
        message="Lyra completed 'Inscribe the Master Benchmark Scorecard'.",
        events=(
            EngineEvent(
                event_type="PARTY_SLOT_UNLOCKED",
                message="Profile Level 25 reached! Party Slot 2 unlocked.",
                data={"threshold": 25, "slot_number": 2, "profile_level": 25, "unlocked_slots": 2},
            ),
        ),
        data={
            "character_name": "Lyra",
            "base_xp": 450,
            "bonus_xp": 31,
            "effective_xp": 481,
            "xp_awarded": 481,
            "gold_awarded": 1350,
            "old_level": 24,
            "new_level": 25,
            "xp_into_level": 151,
            "xp_for_next": 340,
            "profile_level": 25,
            "unlocked_slots": 2,
        },
    )
    footer = render_engine_footer(res)
    _assert_plain_text_no_ansi(footer)
    assert footer == (
        "[Engine] +481 XP (450 base + 31 gear) | +1,350g | "
        "Lyra Lv 24->25 (151/340 XP) | Profile Lv 25 (Slots: 2/5) | Slot 2 UNLOCKED!"
    )

    # Blocked action footer.
    blocked = ActionResult(
        ok=False,
        code="LLM_COMPLETION_FORBIDDEN",
        message="The LLM cannot submit quest evidence.",
    )
    assert render_engine_footer(blocked) == (
        "[Engine] Blocked (LLM_COMPLETION_FORBIDDEN): The LLM cannot submit quest evidence."
    )


def test_fallback_renderer_produces_complete_self_contained_responses() -> None:
    prof = _empty_profile()

    # 1. Onboarding fallback after creating a character.
    res_create = execute_command(
        prof,
        '/legends create --name "Lyra" --class artificer --ancestry elf',
        clock=_clock,
        rng=random.Random(1),
    )
    fb_create = render_fallback_response(res_create, prof, clock=_clock)
    _assert_plain_text_no_ansi(fb_create)
    assert "[Engine] Recruited Lyra (Lv 1)" in fb_create
    assert "Status: Lyra Lv 1" in fb_create
    assert "Suggested next command: `/legends accept " in fb_create

    # 2. Read-only action delegates cleanly to full MUD view.
    res_status = execute_command(prof, "/legends status", clock=_clock)
    assert render_fallback_response(res_status, prof, clock=_clock) == render_status(
        prof, clock=_clock
    )

    # 3. Purchase suggests equipping the newly purchased item.
    prof.gold = 500
    res_buy = execute_command(prof, "/legends buy item_rusty_compiler_staff", clock=_clock)
    fb_buy = render_fallback_response(res_buy, prof, clock=_clock)
    assert "[Engine] Bought Rusty Compiler Staff | -300g | Wallet: 200g" in fb_buy
    assert "Suggested next command: `/legends equip item_rusty_compiler_staff`" in fb_buy

    # 4. Failed action renders friendly recovery without crashing.
    res_fail = execute_command(prof, "/legends buy item_sovereign_weights_glaive", clock=_clock)
    fb_fail = render_fallback_response(res_fail, prof, clock=_clock)
    assert "Could not complete that action:" in fb_fail
    assert "[Engine] Blocked (" in fb_fail
    assert "Suggested next command: `/legends " in fb_fail
