"""Unit tests for Milestone 5 — 24-item catalog, player-only shop, gear, and unboosted gold."""

from __future__ import annotations

import copy
import json
import random
from collections import Counter
from datetime import datetime, timezone

import pytest

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.items import ITEM_CATALOG, ITEM_REGISTRY, get_item
from local_legends.engine.models import CompletedQuestRecord, InventoryEntry, Profile
from local_legends.engine.party import add_character, switch_active_character
from local_legends.engine.progression import (
    _award_quest_reward,
    cumulative_xp_for_level,
    equipped_xp_bonus_pct,
)
from local_legends.engine.quests import complete_quest
from local_legends.engine.quests_data import CORE_QUESTS, QUEST_REGISTRY
from local_legends.engine.shop import buy_item, equip_item, list_shop, unequip_slot

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def _make_profile(*, gold: int = 0, level: int = 1) -> Profile:
    prof = Profile(profile_id="prof_shop", created_at=T0_ISO, updated_at=T0_ISO)
    char = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, char).ok is True
    if level > 1:
        prof.characters[0].xp = cumulative_xp_for_level(level)
        prof.characters[0].level = level
        prof.lifetime_xp = prof.characters[0].xp
    prof.gold = gold
    return prof


def _mark_quest_done(profile: Profile, quest_id: str) -> None:
    profile.completed_quests[quest_id] = CompletedQuestRecord(
        completed_at=T0_ISO,
        character_id=profile.characters[0].id,
        verification_mode="structured_evidence",
        base_xp=100,
        bonus_xp=0,
        effective_xp=100,
        gold_awarded=300,
    )


def test_item_catalog_integrity_slot_counts_price_range_and_prereqs() -> None:
    gear_items = [item for item in ITEM_CATALOG if not item.consumable]
    consumables = [item for item in ITEM_CATALOG if item.consumable]
    assert len(gear_items) == 24
    assert len(consumables) == 1
    assert len(ITEM_CATALOG) == 25
    ids = [item.id for item in ITEM_CATALOG]
    assert len(ids) == len(set(ids))
    assert len(ITEM_REGISTRY) == len(ITEM_CATALOG)

    slot_counts = Counter(item.slot for item in gear_items)
    assert set(slot_counts.keys()) == set(balance.EQUIPMENT_SLOTS)
    for slot in balance.EQUIPMENT_SLOTS:
        assert slot_counts[slot] >= 6

    prices = [item.price for item in gear_items]
    assert min(prices) <= 300
    assert max(prices) > 15_000

    # SPEC.md §8.2 referenced items and Recovery Potion are present.
    assert get_item("item_rusty_compiler_staff") is not None
    assert get_item("title_first_spark") is not None
    potion = get_item(balance.POTION_ITEM_ID)
    assert potion is not None
    assert potion.consumable is True
    assert potion.unique is False
    assert potion.price == balance.POTION_PRICE
    assert potion.xp_bonus_pct == 0

    for item in gear_items:
        assert item.slot in balance.EQUIPMENT_SLOTS
        assert item.rarity in balance.ALLOWED_ITEM_RARITIES
        assert item.price == balance.ITEM_RARITY_PRICES[item.rarity]
        assert item.xp_bonus_pct == balance.ITEM_RARITY_XP_BONUS_PCT[item.rarity]
        assert item.min_profile_level >= 1
        assert item.unique is True
        assert item.name.strip() and item.description.strip()
        for qid in item.required_quests:
            assert qid in QUEST_REGISTRY, f"Item {item.id!r} references unknown quest {qid!r}"

    # Verify exact economy totals (24 gear items unchanged at 150,000g).
    assert sum(item.price for item in gear_items) == 150_000
    assert sum(q.gold_reward for q in CORE_QUESTS) == 39_150


def test_list_shop_filtering_and_status_flags() -> None:
    prof = _make_profile(gold=500)
    all_listings = list_shop(prof)
    assert len(all_listings) == len(ITEM_CATALOG)

    weapons = list_shop(prof, slot="weapon")
    assert len(weapons) == 6
    assert all(entry.item.slot == "weapon" for entry in weapons)

    staff = next(e for e in weapons if e.item.id == "item_rusty_compiler_staff")
    assert staff.owned is False
    assert staff.affordable is True
    assert staff.can_buy is True

    halberd = next(e for e in weapons if e.item.id == "item_tensor_forged_halberd")
    assert halberd.can_buy is False
    assert halberd.min_profile_level_met is False
    assert halberd.missing_prerequisites == ("bench_baseline_speed",)

    with pytest.raises(ValueError):
        list_shop(prof, slot="boots")


@pytest.mark.parametrize("bad_caller", ["llm", "system", "unknown"])
def test_non_player_callers_rejected_on_buy_equip_and_unequip(bad_caller: str) -> None:
    prof = _make_profile(gold=5000)
    assert buy_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock).ok is True
    assert equip_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock).ok is True

    snap = copy.deepcopy(prof)
    expected_code = (
        "LLM_ACTION_FORBIDDEN"
        if bad_caller == "llm"
        else ("CALLER_NOT_ALLOWED" if bad_caller == "system" else "INVALID_CALLER_SOURCE")
    )

    res_buy = buy_item(prof, "item_copper_token_charm", caller_source=bad_caller, clock=_clock)
    assert res_buy.ok is False
    assert res_buy.code == expected_code
    assert prof == snap

    res_eq = equip_item(prof, "item_rusty_compiler_staff", caller_source=bad_caller, clock=_clock)
    assert res_eq.ok is False
    assert res_eq.code == expected_code
    assert prof == snap

    res_uneq = unequip_slot(prof, "weapon", caller_source=bad_caller, clock=_clock)
    assert res_uneq.ok is False
    assert res_uneq.code == expected_code
    assert prof == snap


def test_buy_item_validation_zero_mutation_and_xp_invariance() -> None:
    prof = _make_profile(gold=200)
    snap = copy.deepcopy(prof)

    # Unknown item rejected.
    res_unknown = buy_item(prof, "item_infinity_gpu", caller_source="player", clock=_clock)
    assert res_unknown.ok is False
    assert res_unknown.code == "UNKNOWN_ITEM_ID"
    assert prof == snap

    # Missing quest prerequisite rejected.
    res_prereq = buy_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock)
    assert res_prereq.ok is False
    assert res_prereq.code == "PREREQUISITE_NOT_MET"
    assert res_prereq.data["missing_prerequisites"] == ["models_choose_first_model"]
    assert prof == snap

    # Level prerequisite rejected even if quest done and gold sufficient.
    prof.gold = 5000
    _mark_quest_done(prof, "bench_baseline_speed")
    snap_lvl = copy.deepcopy(prof)
    res_lvl = buy_item(prof, "item_tensor_forged_halberd", caller_source="player", clock=_clock)
    assert res_lvl.ok is False
    assert res_lvl.code == "LEVEL_REQUIREMENT_NOT_MET"
    assert prof == snap_lvl

    # Insufficient gold rejected; gold never goes negative.
    prof.gold = 299
    snap_gold = copy.deepcopy(prof)
    res_poor = buy_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock)
    assert res_poor.ok is False
    assert res_poor.code == "INSUFFICIENT_GOLD"
    assert prof.gold == 299
    assert prof == snap_gold

    # Valid purchase deducts exact price and NEVER alters XP, level, or lifetime_xp.
    prof.gold = 300
    xp_before = prof.characters[0].xp
    level_before = prof.characters[0].level
    lifetime_before = prof.lifetime_xp

    res_ok = buy_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock)
    assert res_ok.ok is True
    assert res_ok.code == "ITEM_PURCHASED"
    assert prof.gold == 0
    assert [e.item_id for e in prof.inventory] == ["item_rusty_compiler_staff"]
    assert prof.characters[0].xp == xp_before
    assert prof.characters[0].level == level_before
    assert prof.lifetime_xp == lifetime_before

    # Buying an already-owned unique item is rejected cleanly.
    prof.gold = 1000
    snap_owned = copy.deepcopy(prof)
    res_dup = buy_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock)
    assert res_dup.ok is False
    assert res_dup.code == "ALREADY_OWNED"
    assert prof == snap_owned


def test_equip_unequip_and_single_holder_party_exclusivity() -> None:
    prof = _make_profile(gold=5000, level=25)
    _mark_quest_done(prof, "models_choose_first_model")

    c2 = build_character(
        created_at=T0_ISO,
        character_id="c2",
        name="Bram",
        character_class="scholar",
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof, c2).ok is True

    # Cannot equip an unowned item.
    res_unowned = equip_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock)
    assert res_unowned.ok is False
    assert res_unowned.code == "ITEM_NOT_OWNED"

    # Buy two weapons into shared party inventory.
    assert buy_item(prof, "item_rusty_compiler_staff", caller_source="player", clock=_clock).ok is True
    assert buy_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock).ok is True

    # Character 1 equips shortblade (+2%).
    res_eq = equip_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock)
    assert res_eq.ok is True
    assert res_eq.code == "ITEM_EQUIPPED"
    assert prof.characters[0].equipped.weapon == "item_quantized_shortblade"
    assert equipped_xp_bonus_pct(prof, character_id="c1") == 2

    # Re-equipping same item is idempotent.
    assert (
        equip_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock).code
        == "ALREADY_EQUIPPED"
    )

    # Character 2 CANNOT equip the same unique item while Character 1 holds it.
    assert switch_active_character(prof, "c2").ok is True
    res_held = equip_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock)
    assert res_held.ok is False
    assert res_held.code == "ITEM_EQUIPPED_BY_OTHER"
    assert res_held.data["equipped_by_character_id"] == "c1"
    assert prof.characters[1].equipped.weapon is None

    # Character 1 swapping to staff frees the shortblade for Character 2.
    res_swap = equip_item(
        prof, "item_rusty_compiler_staff", caller_source="player", character_id="c1", clock=_clock
    )
    assert res_swap.ok is True
    assert res_swap.data["previous_item_id"] == "item_quantized_shortblade"
    assert equipped_xp_bonus_pct(prof, character_id="c1") == 0

    res_c2_eq = equip_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock)
    assert res_c2_eq.ok is True
    assert prof.characters[1].equipped.weapon == "item_quantized_shortblade"
    assert equipped_xp_bonus_pct(prof, character_id="c2") == 2

    # Unequipping removes item and clears bonus; unequipping empty slot fails cleanly.
    res_uneq = unequip_slot(prof, "weapon", caller_source="player", clock=_clock)
    assert res_uneq.ok is True
    assert res_uneq.code == "ITEM_UNEQUIPPED"
    assert prof.characters[1].equipped.weapon is None
    assert equipped_xp_bonus_pct(prof, character_id="c2") == 0

    assert unequip_slot(prof, "weapon", caller_source="player", clock=_clock).code == "SLOT_ALREADY_EMPTY"
    assert unequip_slot(prof, "helmet", caller_source="player", clock=_clock).code == "INVALID_SLOT"


def test_geared_completion_awards_boosted_xp_but_unboosted_gold_and_unequip_removes_bonus() -> None:
    prof = _make_profile(gold=10_000, level=25)
    for qid in (
        "bench_baseline_speed",
        "voice_audio_stack_survey",
        "forge_install_harness",
        "forge_first_local_inference",
    ):
        _mark_quest_done(prof, qid)

    assert buy_item(prof, "item_tensor_forged_halberd", caller_source="player", clock=_clock).ok is True
    assert buy_item(prof, "item_whispering_tuning_fork", caller_source="player", clock=_clock).ok is True
    assert equip_item(prof, "item_tensor_forged_halberd", caller_source="player", clock=_clock).ok is True
    assert equip_item(prof, "item_whispering_tuning_fork", caller_source="player", clock=_clock).ok is True
    assert equipped_xp_bonus_pct(prof) == 7

    # Inactive party member's gear does NOT buff active character.
    c2 = build_character(
        created_at=T0_ISO,
        character_id="c2",
        name="Bram",
        character_class="scholar",
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof, c2).ok is True
    assert switch_active_character(prof, "c2").ok is True
    assert equipped_xp_bonus_pct(prof) == 0

    # Switch back to Character 1 (+7% gear bonus) and complete a Tier-2 (250 base XP) quest.
    assert switch_active_character(prof, "c1").ok is True
    gold_before = prof.gold
    xp_before = prof.characters[0].xp

    res_q = complete_quest(
        prof,
        "forge_system_prompt_craft",
        verification_mode="player_attestation",
        caller_source="player",
        evidence={"note": "Configured a reusable system prompt preset locally."},
        clock=_clock,
    )
    assert res_q.ok is True
    # Boosted XP: 250 + (250 * 7) // 100 = 267 XP.
    # Unboosted gold: strictly 250 * 3 = 750g (NOT 267 * 3 = 801g!).
    assert res_q.data["base_xp"] == 250
    assert res_q.data["bonus_xp"] == 17
    assert res_q.data["effective_xp"] == 267
    assert res_q.data["gold_awarded"] == 750
    assert prof.characters[0].xp == xp_before + 267
    assert prof.gold == gold_before + 750

    # Completion record & events clearly show base_xp, bonus_xp, effective_xp, and gold_awarded.
    rec = prof.completed_quests["forge_system_prompt_craft"]
    assert rec.base_xp == 250
    assert rec.bonus_xp == 17
    assert rec.effective_xp == 267
    assert rec.gold_awarded == 750

    q_event = next(ev for ev in res_q.events if ev.event_type == "QUEST_COMPLETED")
    assert q_event.data["base_xp"] == 250
    assert q_event.data["bonus_xp"] == 17
    assert q_event.data["effective_xp"] == 267
    assert q_event.data["gold_awarded"] == 750

    r_event = next(ev for ev in res_q.events if ev.event_type == "REWARD_AWARDED")
    assert r_event.data["base_xp"] == 250
    assert r_event.data["bonus_xp"] == 17
    assert r_event.data["effective_xp"] == 267
    assert r_event.data["gold_awarded"] == 750

    # Unequipping both items fully removes the bonus.
    assert unequip_slot(prof, "weapon", caller_source="player", clock=_clock).ok is True
    assert unequip_slot(prof, "trinket", caller_source="player", clock=_clock).ok is True
    assert equipped_xp_bonus_pct(prof) == 0

    res_q2 = complete_quest(
        prof,
        "forge_offline_airplane_trial",
        verification_mode="player_attestation",
        caller_source="player",
        evidence={"note": "Verified loopback-only local inference with Wi-Fi disabled."},
        clock=_clock,
    )
    assert res_q2.ok is True
    assert res_q2.data["base_xp"] == 250
    assert res_q2.data["bonus_xp"] == 0
    assert res_q2.data["effective_xp"] == 250
    assert res_q2.data["gold_awarded"] == 750


def test_xp_bonus_cap_at_25_and_tampered_save_stacking_defenses() -> None:
    prof = _make_profile(gold=100_000, level=65)
    for qid in (
        "models_task_routing_matrix",
        "bench_full_setup_scorecard",
        "bench_kv_cache_quantization",
        "bench_personal_eval_suite",
        "forge_reproducible_preset",
        "voice_full_local_loop",
        "plugins_connect_local_editor",
    ):
        _mark_quest_done(prof, qid)

    # Equip 4 mythic items: 4 * 12% = 48% raw -> capped strictly at 25%!
    for iid in (
        "item_sovereign_weights_glaive",
        "item_eternal_context_chronometer",
        "item_aegis_of_the_offline_citadel",
        "title_grand_archivist_of_silicon",
    ):
        assert buy_item(prof, iid, caller_source="player", clock=_clock).ok is True
        assert equip_item(prof, iid, caller_source="player", clock=_clock).ok is True

    assert equipped_xp_bonus_pct(prof) == balance.MAX_EQUIPPED_XP_BONUS_PCT == 25
    res_capped = _award_quest_reward(prof, 100)
    assert res_capped.ok is True
    assert res_capped.data["base_xp"] == 100
    assert res_capped.data["bonus_xp"] == 25
    assert res_capped.data["effective_xp"] == 125
    # Gold remains unboosted: 100 * 3 = 300g!
    assert res_capped.data["gold_awarded"] == 300

    # Tampered save defense 1: same mythic weapon stuffed into all 4 slots counts only once (12%).
    prof_dup = _make_profile(gold=0, level=65)
    prof_dup.inventory.append(
        InventoryEntry(item_id="item_sovereign_weights_glaive", quantity=1, acquired_at=T0_ISO)
    )
    prof_dup.characters[0].equipped.weapon = "item_sovereign_weights_glaive"
    prof_dup.characters[0].equipped.trinket = "item_sovereign_weights_glaive"
    prof_dup.characters[0].equipped.cloak = "item_sovereign_weights_glaive"
    prof_dup.characters[0].equipped.title = "item_sovereign_weights_glaive"
    assert equipped_xp_bonus_pct(prof_dup) == 12

    # Tampered save defense 2: unowned or unknown equipped items grant 0%.
    prof_phantom = _make_profile(gold=0, level=65)
    prof_phantom.characters[0].equipped.weapon = "item_sovereign_weights_glaive"
    prof_phantom.characters[0].equipped.trinket = "item_nonexistent_exploit"
    assert equipped_xp_bonus_pct(prof_phantom) == 0


def test_full_profile_with_inventory_and_equipped_gear_json_round_trip() -> None:
    prof = _make_profile(gold=5000, level=25)
    _mark_quest_done(prof, "models_choose_first_model")
    _mark_quest_done(prof, "forge_first_local_inference")

    c2 = build_character(
        created_at=T0_ISO,
        character_id="c2",
        name="Bram",
        character_class="ranger",
        ancestry="goblin",
        rng=random.Random(9),
    )
    assert add_character(prof, c2).ok is True

    assert buy_item(prof, "item_quantized_shortblade", caller_source="player", clock=_clock).ok is True
    assert buy_item(prof, "item_copper_token_charm", caller_source="player", clock=_clock).ok is True
    assert buy_item(prof, "title_first_spark", caller_source="player", clock=_clock).ok is True
    assert (
        equip_item(
            prof, "item_quantized_shortblade", caller_source="player", character_id="c1", clock=_clock
        ).ok
        is True
    )
    assert (
        equip_item(
            prof, "item_copper_token_charm", caller_source="player", character_id="c2", clock=_clock
        ).ok
        is True
    )
    assert (
        equip_item(
            prof, "title_first_spark", caller_source="player", character_id="c1", clock=_clock
        ).ok
        is True
    )

    encoded = json.dumps(prof.to_dict())
    reloaded = Profile.from_dict(json.loads(encoded))

    assert reloaded == prof
    assert reloaded.schema_version == balance.CURRENT_SCHEMA_VERSION == 2
    assert equipped_xp_bonus_pct(reloaded, character_id="c1") == 2
    assert equipped_xp_bonus_pct(reloaded, character_id="c2") == 0
