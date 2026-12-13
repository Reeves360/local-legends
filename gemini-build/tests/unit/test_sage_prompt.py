"""Unit tests for Milestone 8 Task 8.1 — compact state snapshot and Sage persona prompt."""

from __future__ import annotations

import copy
import random
import re
from datetime import datetime, timezone

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.commands import COMMAND_SPECS
from local_legends.engine.models import (
    ActiveQuest,
    BountyRecord,
    Character,
    CompletedQuestRecord,
    InventoryEntry,
    Profile,
)
from local_legends.engine.party import add_character
from local_legends.engine.progression import cumulative_xp_for_level
from local_legends.engine.quests_data import CORE_QUESTS
from local_legends.sage.prompt import (
    MAX_PERSONA_PROMPT_CHARS,
    MAX_SNAPSHOT_CHARS,
    build_sage_context,
    build_sage_system_prompt,
    build_state_snapshot,
)

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def _make_worst_case_full_party_profile() -> Profile:
    """Stress fixture: 5 characters with max-length 40-char names, all 45 core quests
    completed, 5 daily bounties claimed, 4 mythic items equipped, huge gold & XP."""
    xp_lv25 = cumulative_xp_for_level(25)
    chars: list[Character] = []
    for i in range(1, 6):
        max_name = f"Adventurer{i}_" + ("X" * (balance.MAX_NAME_LENGTH - len(f"Adventurer{i}_")))
        assert len(max_name) == balance.MAX_NAME_LENGTH
        chars.append(
            Character(
                id=f"char_worst_{i}",
                name=max_name,
                character_class=balance.ALLOWED_CLASSES[i % len(balance.ALLOWED_CLASSES)],
                gender="non-binary",
                ancestry="dragonborn",
                xp=xp_lv25 + 999_999 if i == 1 else xp_lv25,
                level=100 if i == 1 else 25,
                created_at=T0_ISO,
            )
        )

    equipped_ids = [
        "item_sovereign_weights_glaive",
        "item_eternal_context_chronometer",
        "item_aegis_of_the_offline_citadel",
        "title_grand_archivist_of_silicon",
    ]
    chars[0].equipped.weapon = equipped_ids[0]
    chars[0].equipped.trinket = equipped_ids[1]
    chars[0].equipped.cloak = equipped_ids[2]
    chars[0].equipped.title = equipped_ids[3]

    prof = Profile(
        profile_id="prof_worst",
        created_at=T0_ISO,
        updated_at=T0_ISO,
        active_character_id=chars[0].id,
        gold=999_999_999,
        lifetime_xp=123_456_789,
        unlocked_slots=5,
        characters=chars,
        inventory=[
            InventoryEntry(item_id=iid, quantity=1, acquired_at=T0_ISO) for iid in equipped_ids
        ],
        active_quests=[
            ActiveQuest(quest_id="bounty_scout_new_model", started_at=T0_ISO),
            ActiveQuest(quest_id="bounty_benchmark_new_setup", started_at=T0_ISO),
            ActiveQuest(quest_id="bounty_test_new_plugin", started_at=T0_ISO),
            ActiveQuest(quest_id="bounty_prompt_craft_challenge", started_at=T0_ISO),
        ],
        completed_quests={
            q.id: CompletedQuestRecord(
                completed_at=T0_ISO,
                character_id=chars[0].id,
                verification_mode="structured_evidence",
                base_xp=q.xp_reward,
                bonus_xp=0,
                effective_xp=q.xp_reward,
                gold_awarded=q.gold_reward,
            )
            for q in CORE_QUESTS
        },
        bounty_completions=[
            BountyRecord(
                quest_id="bounty_scout_new_model",
                target_key=f"secret_model_path_/home/user/private_{idx}",
                completed_at=T0_ISO,
                character_id=chars[0].id,
                base_xp=150,
                bonus_xp=0,
                effective_xp=150,
                gold_awarded=450,
            )
            for idx in range(balance.MAX_DAILY_BOUNTIES)
        ],
    )
    return prof


def test_empty_party_onboarding_snapshot_renders_cleanly_without_error() -> None:
    empty = Profile(profile_id="prof_new", created_at=T0_ISO, updated_at=T0_ISO)
    snap_before = copy.deepcopy(empty)

    snapshot = build_state_snapshot(empty, clock=_clock)
    assert len(snapshot) <= MAX_SNAPSHOT_CHARS
    assert "ONBOARDING" in snapshot
    assert "/legends create" in snapshot
    assert "0/45" in snapshot
    assert "5/5" in snapshot
    assert empty == snap_before


def test_worst_case_snapshot_stays_under_1200_chars_is_read_only_and_hides_paths() -> None:
    prof = _make_worst_case_full_party_profile()
    before = copy.deepcopy(prof)

    snapshot = build_state_snapshot(prof, clock=_clock)
    assert len(snapshot) <= MAX_SNAPSHOT_CHARS, (
        f"Worst-case snapshot ({len(snapshot)} chars) exceeded {MAX_SNAPSHOT_CHARS}"
    )
    assert prof == before  # strictly read-only

    # Contains core authoritative facts
    assert "45/45 core quests" in snapshot
    assert "Daily Bounties Left: 0/5" in snapshot
    assert "Slots: 5/5" in snapshot
    assert "Gear XP Bonus: +25%" in snapshot

    # Never leaks target_key / filesystem paths / evidence text
    assert "/home/user/private" not in snapshot
    assert "profile.json" not in snapshot
    assert "C:\\" not in snapshot
    assert "\x1b" not in snapshot


def test_mid_game_snapshot_includes_all_required_sections() -> None:
    prof = Profile(profile_id="prof_mid", created_at=T0_ISO, updated_at=T0_ISO)
    c1 = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class="artificer",
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    prof.characters[0].xp = 450
    prof.characters[0].level = 4
    prof.gold = 1200
    prof.inventory.append(
        InventoryEntry(item_id="item_quantized_shortblade", quantity=1, acquired_at=T0_ISO)
    )
    prof.characters[0].equipped.weapon = "item_quantized_shortblade"
    prof.active_quests.append(ActiveQuest(quest_id="forge_install_harness", started_at=T0_ISO))

    snapshot = build_state_snapshot(prof, clock=_clock)
    assert len(snapshot) <= MAX_SNAPSHOT_CHARS
    assert "Lyra (elf artificer) Lv 4 (120/130 XP)" in snapshot
    assert "Gold: 1200g" in snapshot
    assert "Gear XP Bonus: +2%" in snapshot
    assert "Quantized Shortblade" in snapshot
    assert "forge_install_harness" in snapshot
    assert "Suggested Next:" in snapshot


def test_sage_persona_prompt_compact_non_authoritative_and_synced_with_command_registry() -> None:
    prompt = build_sage_system_prompt()
    concise = build_sage_system_prompt(concise_mode=True)

    assert len(prompt) <= MAX_PERSONA_PROMPT_CHARS
    assert len(concise) <= MAX_PERSONA_PROMPT_CHARS
    assert "The computer is your dungeon" in prompt
    assert "Sage" in prompt
    assert "NEVER invent" in prompt
    assert "[Engine]" in prompt
    assert "Ollama" in prompt and "LM Studio" in prompt and "llama.cpp" in prompt
    assert "hermes" not in prompt.lower()

    # Every `/legends <subcmd>` mentioned in the prompt must exist in COMMAND_SPECS,
    # AND every command in COMMAND_SPECS must appear in the prompt (zero drift!).
    mentioned = set(re.findall(r"/legends ([a-z][a-z0-9-]*)", prompt))
    assert mentioned == set(COMMAND_SPECS.keys())


def test_build_sage_context_combines_prompt_and_snapshot() -> None:
    empty = Profile(profile_id="prof_ctx", created_at=T0_ISO, updated_at=T0_ISO)
    ctx = build_sage_context(empty, clock=_clock)
    assert "You are Sage" in ctx
    assert "[LOCAL LEGENDS STATE]" in ctx
