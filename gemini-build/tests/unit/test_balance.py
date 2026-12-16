"""Unit tests for Milestone 1 Task 1.1 — single balance constants module."""

from __future__ import annotations

import pytest

from local_legends.engine import balance


def test_settled_progression_and_party_constants() -> None:
    assert balance.GOLD_PER_XP == 3
    assert balance.MAX_PARTY_SIZE == 5
    assert balance.PARTY_UNLOCK_INTERVAL == 25
    assert balance.PARTY_UNLOCK_THRESHOLDS == (25, 50, 75, 100)
    assert len(balance.PARTY_UNLOCK_THRESHOLDS) == balance.MAX_PARTY_SIZE - 1
    assert balance.STARTING_CHARACTER_LEVEL == 1
    assert balance.STARTING_CHARACTER_XP == 0
    assert balance.STARTING_UNLOCKED_SLOTS == 1
    assert balance.CURRENT_SCHEMA_VERSION == 2


def test_provisional_tuning_constants_live_in_balance() -> None:
    assert balance.XP_BASE == 100
    assert balance.XP_STEP == 10
    assert balance.MAX_DAILY_BOUNTIES == 5
    assert dict(balance.QUEST_TIER_XP) == {
        "tier_1": 100,
        "tier_2": 250,
        "tier_3": 450,
        "bounty": 150,
    }
    assert all(xp > 0 for xp in balance.QUEST_TIER_XP.values())
    assert balance.ALLOWED_CLASSES == (
        "artificer",
        "scholar",
        "bard",
        "ranger",
        "sentinel",
        "alchemist",
    )
    assert balance.COMMAND_NAMESPACE == "/legends"


def test_settled_ancestries_and_appearance_fields_exact() -> None:
    assert balance.ALLOWED_ANCESTRIES == (
        "human",
        "elf",
        "dwarf",
        "halfling",
        "gnome",
        "half-elf",
        "half-orc",
        "orc",
        "tiefling",
        "dragonborn",
        "goblin",
    )
    assert len(balance.ALLOWED_ANCESTRIES) == 11
    assert len(set(balance.ALLOWED_ANCESTRIES)) == 11

    assert balance.APPEARANCE_FIELDS == (
        "height",
        "build",
        "skin",
        "hair",
        "eyes",
        "makeup",
        "facial_hair",
    )
    assert len(balance.APPEARANCE_FIELDS) == 7
    assert set(balance.APPEARANCE_MAX_LENGTHS.keys()) == set(balance.APPEARANCE_FIELDS)
    assert all(limit > 0 for limit in balance.APPEARANCE_MAX_LENGTHS.values())


def test_forbidden_llm_fields_include_core_state_keys() -> None:
    for key in ("xp", "gold", "level", "unlocked_slots", "bypass_verification"):
        assert key in balance.FORBIDDEN_LLM_FIELDS


def test_balance_collections_are_immutable() -> None:
    assert isinstance(balance.ALLOWED_ANCESTRIES, tuple)
    assert isinstance(balance.ALLOWED_CLASSES, tuple)
    assert isinstance(balance.APPEARANCE_FIELDS, tuple)
    assert isinstance(balance.FORBIDDEN_LLM_FIELDS, frozenset)

    with pytest.raises(TypeError):
        balance.QUEST_TIER_XP["tier_1"] = 9999  # type: ignore[index]

    with pytest.raises(TypeError):
        balance.APPEARANCE_MAX_LENGTHS["height"] = 9999  # type: ignore[index]

    with pytest.raises(TypeError):
        balance.ITEM_RARITY_PRICES["common"] = 0  # type: ignore[index]

    with pytest.raises(TypeError):
        balance.ITEM_RARITY_XP_BONUS_PCT["legendary"] = 999  # type: ignore[index]


def test_provisional_shop_balance_constants_live_in_balance() -> None:
    assert set(balance.ITEM_RARITY_PRICES.keys()) == set(balance.ALLOWED_ITEM_RARITIES)
    assert set(balance.ITEM_RARITY_XP_BONUS_PCT.keys()) == set(balance.ALLOWED_ITEM_RARITIES)
    assert all(price > 0 for price in balance.ITEM_RARITY_PRICES.values())
    assert all(pct >= 0 for pct in balance.ITEM_RARITY_XP_BONUS_PCT.values())
    assert balance.MAX_EQUIPPED_XP_BONUS_PCT == 25


def test_provisional_hp_decay_constants_live_in_balance() -> None:
    assert balance.MAX_CHARACTER_HP == 100
    assert balance.HP_DECAY_INTERVAL_HOURS == 24
    assert balance.HP_DECAY_PCT_PER_INTERVAL == 10
    assert balance.HP_TIRED_THRESHOLD_PCT == 40
    assert balance.HP_FAINTED_THRESHOLD == 0
    assert balance.POTION_ITEM_ID == "item_recovery_potion"
    assert balance.POTION_HEAL_PCT == 40
    assert balance.POTION_PRICE > 0
    for key in ("hp", "max_hp", "heal_amount", "last_activity"):
        assert key in balance.FORBIDDEN_LLM_FIELDS
