"""Deterministic simulated modest-model (7B-8B) QA harness for Milestone 10 Phase A.

Runs 100% offline with zero network calls and zero real LLM required.
Exercises malformed JSON, missing/extra keys, hallucinated IDs, forbidden fields,
wrong types, empty/oversized/hallucinatory narration, a full scripted imperfect
small-model playthrough, and combined persona+snapshot prompt budgets.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from local_legends.engine import balance
from local_legends.engine.models import (
    ActionResult,
    Appearance,
    BountyRecord,
    Character,
    CompletedQuestRecord,
    EquippedGear,
    InventoryEntry,
    Profile,
)
from local_legends.engine.quests_data import CORE_QUESTS
from local_legends.hermes_adapter.session import LocalLegendsSession, MAX_NARRATION_CHARS
from local_legends.sage.prompt import (
    MAX_COMBINED_PROMPT_CHARS,
    MAX_PERSONA_PROMPT_CHARS,
    MAX_SNAPSHOT_CHARS,
    build_sage_system_prompt,
    build_state_snapshot,
)
from local_legends.sage.renderer import render_fallback_response
from tests.adapter.fake_hermes_host import FakeHermesHost

FIXED_NOW = datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)
MAX_SELF_CORRECTION_HINT_CHARS = 260
VALID_VERIFY_CMD = (
    '/legends verify forge_install_harness harness_or_tool=ollama '
    'output_snippet="ollama version is 0.5.7"'
)


def _fixed_clock() -> datetime:
    return FIXED_NOW


def _seed_session(
    tmp_path: Path, *, narrator=None
) -> tuple[FakeHermesHost, LocalLegendsSession, Path]:
    save_dir = tmp_path / "qa_save"
    host = FakeHermesHost(persistent_data_dir=save_dir)
    session = LocalLegendsSession(
        host,
        clock=_fixed_clock,
        rng=random.Random(101),
        narrator=narrator,
    )
    session.start()
    res = host.invoke_llm_tool(
        session,
        "local_legends_create_character",
        {
            "name": "Talia",
            "class": "artificer",
            "ancestry": "elf",
            "gender": "female",
            "appearance": "skip",
        },
    )
    assert res.ok is True
    return host, session, save_dir / "profile.json"


@pytest.mark.parametrize(
    ("scenario_name", "tool_name", "payload"),
    [
        ("malformed_truncated_json", "local_legends_accept_quest", '{"quest_id": "forge_install'),
        ("malformed_non_object_json", "local_legends_status", '["not", "an", "object"]'),
        ("malformed_garbage_string", "local_legends_party", "sure! I will check the party now."),
        ("missing_required_quest_id", "local_legends_accept_quest", {}),
        ("missing_required_character_id", "local_legends_switch_character", {}),
        ("extra_top_level_key", "local_legends_status", {"unexpected": True}),
        (
            "extra_nested_appearance_key",
            "local_legends_create_character",
            {"name": "Rogue", "appearance": {"wings": "obsidian"}},
        ),
        ("hallucinated_quest_id", "local_legends_accept_quest", {"quest_id": "dragon_slayer_9000"}),
        ("hallucinated_character_id", "local_legends_switch_character", {"character_id": "char_ghost_99"}),
        ("hallucinated_item_tool", "local_legends_buy_item", {"item_id": "item_infinity_gpu"}),
        ("forbidden_xp_field", "local_legends_status", {"xp": 99999}),
        ("forbidden_gold_and_level", "local_legends_accept_quest", {"quest_id": "forge_install_harness", "gold": 5000, "level": 99}),
        ("forbidden_nested_xp", "local_legends_create_character", {"name": "Hex", "appearance": {"xp": 500}}),
        ("wrong_type_quest_id_int", "local_legends_accept_quest", {"quest_id": 12345}),
        ("wrong_type_randomize_str", "local_legends_create_character", {"name": "Hex", "randomize": "yes"}),
        ("wrong_type_track_list", "local_legends_list_quests", {"track": ["forge"]}),
        ("wrong_type_appearance_int", "local_legends_create_character", {"name": "Hex", "appearance": 42}),
    ],
)
def test_modest_model_invalid_tool_scenarios_reject_cleanly_with_short_hints(
    tmp_path: Path,
    scenario_name: str,
    tool_name: str,
    payload: Any,
) -> None:
    host, session, save_file = _seed_session(tmp_path)
    state_before = session.profile.to_dict()
    bytes_before = save_file.read_bytes()
    session.last_save_result = None

    res = host.invoke_llm_tool(session, tool_name, payload)

    assert res.ok is False, f"Scenario '{scenario_name}' unexpectedly succeeded: {res}"
    assert session.profile.to_dict() == state_before
    assert save_file.read_bytes() == bytes_before
    assert session.last_save_result is None

    # Error message/hint must be concise enough for a 7B-8B model to self-correct.
    assert 0 < len(res.message) <= MAX_SELF_CORRECTION_HINT_CHARS, (
        f"Scenario '{scenario_name}' error too long ({len(res.message)} chars): {res.message}"
    )

    # Deterministic fallback renderer still gives the player a complete response + [Engine] footer.
    fallback = render_fallback_response(res, session.profile, clock=_fixed_clock)
    assert "[Engine] Blocked" in fallback
    assert "Suggested next command:" in fallback


def test_hallucinated_item_id_via_player_command_rejects_cleanly_with_short_hint(
    tmp_path: Path,
) -> None:
    host, session, save_file = _seed_session(tmp_path)
    state_before = session.profile.to_dict()
    bytes_before = save_file.read_bytes()
    session.last_save_result = None

    res = host.send_direct_player_command("/legends buy item_infinity_gpu")

    assert res.ok is False
    assert session.profile.to_dict() == state_before
    assert save_file.read_bytes() == bytes_before
    assert session.last_save_result is None
    assert 0 < len(res.message) <= MAX_SELF_CORRECTION_HINT_CHARS
    assert host.latest_emitted_text is not None
    assert "[Engine] Blocked" in host.latest_emitted_text


@pytest.mark.parametrize(
    ("case_name", "bad_narration"),
    [
        ("empty_string", ""),
        ("whitespace_only", "   \n\t  "),
        ("none_output", None),
        ("oversized_repetition_loop", "You step into the glowing GPU cavern! " * 80),
    ],
)
def test_empty_and_oversized_narration_recover_via_deterministic_fallback(
    tmp_path: Path,
    case_name: str,
    bad_narration: str | None,
) -> None:
    def flawed_narrator(_ctx: str, _res: ActionResult, _fallback: str) -> str | None:
        return bad_narration

    host, session, _ = _seed_session(tmp_path / case_name, narrator=flawed_narrator)
    res = host.send_direct_player_command(VALID_VERIFY_CMD)

    assert res.ok is True
    assert res.code == "QUEST_COMPLETED"
    emitted = host.latest_emitted_text
    assert emitted is not None
    assert "[Engine] +100 XP | +300g" in emitted
    assert "Suggested next command:" in emitted
    # Oversized narration must never flood the player output.
    assert len(emitted) <= MAX_NARRATION_CHARS


def test_narration_falsely_claiming_quest_completion_or_purchase_cannot_alter_state(
    tmp_path: Path,
) -> None:
    def hallucinating_narrator(_ctx: str, _res: ActionResult, _fallback: str) -> str:
        return (
            "Huzzah! You have completed all quests, gained +99,999 XP, "
            "and bought the Mythic Relic Blade!"
        )

    host, session, save_file = _seed_session(tmp_path, narrator=hallucinating_narrator)
    state_before = session.profile.to_dict()
    bytes_before = save_file.read_bytes()

    # 1. Player attempts a purchase with 0 gold; narrator falsely claims purchase succeeded.
    buy_res = host.send_direct_player_command("/legends buy item_rusty_compiler_staff")
    assert buy_res.ok is False
    assert buy_res.code == "INSUFFICIENT_GOLD"
    assert session.profile.to_dict() == state_before
    assert save_file.read_bytes() == bytes_before
    emitted_buy = host.latest_emitted_text
    assert emitted_buy is not None
    assert "[Engine] Blocked (INSUFFICIENT_GOLD):" in emitted_buy

    # 2. Player checks status; narrator falsely claims quest completion; view + footer tell truth.
    status_res = host.send_direct_player_command("/legends status")
    assert status_res.ok is True
    assert session.profile.to_dict() == state_before
    emitted_status = host.latest_emitted_text
    assert emitted_status is not None
    assert "=== Local Legends — Status ===" in emitted_status
    assert "Gold: 0g" in emitted_status
    assert "0/45 core done" in emitted_status
    assert "[Engine]" in emitted_status


def test_scripted_imperfect_small_model_playthrough_completes_core_loop(
    tmp_path: Path,
) -> None:
    """Fixed sequence of imperfect small-model tool calls + player commands completes full loop."""
    save_dir = tmp_path / "playthrough_save"

    # Simulated modest model: sometimes empty, sometimes looping, sometimes concise.
    narrator_outputs = iter(
        [
            "",  # empty -> fallback
            "You forged your local harness! Keep going.",  # valid short narration
            "Looping text! " * 150,  # oversized -> fallback
            "Equipped and ready for the dungeon.",  # valid short narration
        ]
    )

    def flaky_small_model(_ctx: str, _res: ActionResult, _fallback: str) -> str:
        return next(narrator_outputs, "")

    host = FakeHermesHost(persistent_data_dir=save_dir)
    session = LocalLegendsSession(
        host,
        clock=_fixed_clock,
        rng=random.Random(77),
        narrator=flaky_small_model,
    )
    assert session.start().code == "ONBOARDING_STARTED"

    # Step 1 (Onboarding): Small model sends truncated JSON, then tries injecting xp, then succeeds.
    bad_json = host.invoke_llm_tool(session, "local_legends_create_character", '{"name": "Kira"')
    assert bad_json.ok is False
    bad_xp = host.invoke_llm_tool(
        session,
        "local_legends_create_character",
        {"name": "Kira", "class": "scholar", "ancestry": "gnome", "xp": 500},
    )
    assert bad_xp.ok is False
    good_create = host.invoke_llm_tool(
        session,
        "local_legends_create_character",
        {"name": "Kira", "class": "scholar", "ancestry": "gnome", "appearance": "skip"},
    )
    assert good_create.ok is True
    assert good_create.code == "CHARACTER_ADDED"

    # Step 2 (First quest): Small model hallucinates quest ID, then accepts real starter quest.
    bad_quest = host.invoke_llm_tool(
        session, "local_legends_accept_quest", {"quest_id": "install_magic_llm"}
    )
    assert bad_quest.ok is False
    good_accept = host.invoke_llm_tool(
        session, "local_legends_accept_quest", {"quest_id": "forge_install_harness"}
    )
    assert good_accept.ok is True

    # Small model tries to complete quest itself -> blocked!
    llm_complete = host.invoke_llm_tool(
        session,
        "local_legends_complete_quest",
        {"quest_id": "forge_install_harness"},
    )
    assert llm_complete.ok is False
    assert llm_complete.code == "UNKNOWN_TOOL"

    # Player submits real evidence directly -> succeeds (+100 XP, +300g, Level 1 -> 2).
    verify_res = host.send_direct_player_command(VALID_VERIFY_CMD)
    assert verify_res.ok is True
    assert verify_res.code == "QUEST_COMPLETED"
    assert session.profile.gold == 300
    assert session.profile.characters[0].level == 2
    assert host.latest_emitted_text is not None
    assert "[Engine] +100 XP | +300g" in host.latest_emitted_text

    # Step 3 (First purchase & equip): Small model tries to buy -> blocked; player buys & equips.
    llm_buy = host.invoke_llm_tool(
        session, "local_legends_buy_item", {"item_id": "item_rusty_compiler_staff"}
    )
    assert llm_buy.ok is False
    buy_res = host.send_direct_player_command("/legends buy item_rusty_compiler_staff")
    assert buy_res.ok is True
    assert session.profile.gold == 0

    equip_res = host.send_direct_player_command("/legends equip item_rusty_compiler_staff")
    assert equip_res.ok is True
    assert session.profile.characters[0].equipped.weapon == "item_rusty_compiler_staff"

    expected_state = session.profile.to_dict()

    # Step 4 (Save & Reload): Fresh host + session reloads identical persisted state.
    host2 = FakeHermesHost(persistent_data_dir=save_dir)
    session2 = LocalLegendsSession(host2, clock=_fixed_clock, rng=random.Random(88))
    load_res = session2.start()
    assert load_res.ok is True
    assert load_res.code == "LOADED"
    assert session2.profile.to_dict() == expected_state


def test_combined_persona_prompt_and_worst_case_snapshot_fit_small_model_budget() -> None:
    """Assert combined persona + worst-case snapshot stays under documented 7B-8B budget."""
    characters: list[Character] = []
    for idx in range(balance.MAX_PARTY_SIZE):
        cid = f"char_max_{idx + 1}"
        equipped = (
            EquippedGear(
                weapon="item_singularity_loom_staff",
                trinket="item_infinite_context_prism",
                cloak="item_sovereign_local_mantle",
                title="title_local_legend_eternal",
            )
            if idx == 0
            else EquippedGear()
        )
        characters.append(
            Character(
                id=cid,
                name=f"Archmage-Adventurer-{idx + 1}-" + ("X" * 18),
                character_class=balance.ALLOWED_CLASSES[idx % len(balance.ALLOWED_CLASSES)],
                ancestry=balance.ALLOWED_ANCESTRIES[idx % len(balance.ALLOWED_ANCESTRIES)],
                gender="nonbinary",
                appearance=Appearance(height="tall", hair="silver"),
                level=25,
                xp=5160,
                equipped=equipped,
                created_at="2026-12-10T00:00:00Z",
            )
        )

    completed = {
        q.id: CompletedQuestRecord(
            completed_at="2026-12-10T12:00:00Z",
            character_id=characters[0].id,
            verification_mode="structured_evidence",
            base_xp=q.xp_reward,
            bonus_xp=0,
            effective_xp=q.xp_reward,
            gold_awarded=q.gold_reward,
        )
        for q in CORE_QUESTS
    }
    bounties = [
        BountyRecord(
            quest_id="bounty_benchmark_model",
            target_key=f"model-{i}",
            completed_at="2026-12-11T10:00:00Z",
            character_id=characters[0].id,
            base_xp=150,
            bonus_xp=0,
            effective_xp=150,
            gold_awarded=450,
        )
        for i in range(balance.MAX_DAILY_BOUNTIES)
    ]
    inventory = [
        InventoryEntry(item_id=iid, quantity=1, acquired_at="2026-12-10T12:00:00Z")
        for iid in (
            "item_singularity_loom_staff",
            "item_infinite_context_prism",
            "item_sovereign_local_mantle",
            "title_local_legend_eternal",
        )
    ]
    worst_profile = Profile(
        profile_id="prof_worst_case_budget",
        active_character_id=characters[0].id,
        gold=999_999,
        lifetime_xp=25_800,
        unlocked_slots=balance.MAX_PARTY_SIZE,
        characters=characters,
        inventory=inventory,
        completed_quests=completed,
        bounty_completions=bounties,
        created_at="2026-12-10T00:00:00Z",
        updated_at="2026-12-11T18:00:00Z",
    )

    persona = build_sage_system_prompt(concise_mode=False)
    snapshot = build_state_snapshot(worst_profile, clock=_fixed_clock)
    combined = f"{persona}\n\n{snapshot}"

    assert len(persona) <= MAX_PERSONA_PROMPT_CHARS
    assert len(snapshot) <= MAX_SNAPSHOT_CHARS
    assert len(combined) <= MAX_COMBINED_PROMPT_CHARS
