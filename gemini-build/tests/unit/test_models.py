"""Unit tests for Milestone 1 Task 1.2 — core domain models and strict serialization."""

from __future__ import annotations

import copy
import json

import pytest

from local_legends.engine import balance
from local_legends.engine.models import (
    ActionResult,
    ActiveQuest,
    Appearance,
    BountyRecord,
    Character,
    CompletedQuestRecord,
    EngineEvent,
    EquippedGear,
    InventoryEntry,
    ModelValidationError,
    Preferences,
    Profile,
)


def _sample_profile_dict() -> dict:
    return {
        "schema_version": 2,
        "profile_id": "prof_01JTEST",
        "created_at": "2026-12-10T23:00:00Z",
        "updated_at": "2026-12-10T23:45:00Z",
        "last_activity": "2026-12-10T23:45:00Z",
        "active_character_id": "char_01JTEST",
        "gold": 1500,
        "lifetime_xp": 500,
        "unlocked_slots": 1,
        "characters": [
            {
                "id": "char_01JTEST",
                "name": "Lyra",
                "class": "artificer",
                "gender": "female",
                "ancestry": "elf",
                "appearance": {
                    "height": "tall",
                    "build": "slender",
                    "skin": "warm bronze",
                    "hair": "silver braided",
                    "eyes": "amber",
                    "makeup": "subtle shimmer",
                    "facial_hair": None,
                },
                "xp": 500,
                "level": 5,
                "hp": 100,
                "equipped": {
                    "weapon": "item_rusty_compiler_staff",
                    "trinket": None,
                    "cloak": None,
                    "title": "title_first_spark",
                },
                "created_at": "2026-12-10T23:00:00Z",
            }
        ],
        "inventory": [
            {
                "item_id": "item_rusty_compiler_staff",
                "quantity": 1,
                "acquired_at": "2026-12-10T23:30:00Z",
            }
        ],
        "active_quests": [
            {
                "quest_id": "models_choose_first_model",
                "started_at": "2026-12-10T23:40:00Z",
            }
        ],
        "completed_quests": {
            "forge_install_harness": {
                "completed_at": "2026-12-10T23:20:00Z",
                "character_id": "char_01JTEST",
                "verification_mode": "structured_evidence",
                "base_xp": 100,
                "bonus_xp": 0,
                "effective_xp": 100,
                "gold_awarded": 300,
            },
            "models_download_first": {
                "completed_at": "2026-12-10T23:32:00Z",
                "character_id": "char_01JTEST",
                "verification_mode": "structured_evidence",
                "base_xp": 250,
                "bonus_xp": 0,
                "effective_xp": 250,
                "gold_awarded": 750,
            },
        },
        "bounty_completions": [
            {
                "quest_id": "bounty_benchmark_model",
                "target_key": "llama3.2:3b-q4_k_m",
                "completed_at": "2026-12-10T23:44:00Z",
                "character_id": "char_01JTEST",
                "base_xp": 150,
                "bonus_xp": 0,
                "effective_xp": 150,
                "gold_awarded": 450,
            }
        ],
        "preferences": {
            "concise_mode": False,
        },
    }


def test_profile_full_json_round_trip() -> None:
    raw = _sample_profile_dict()
    profile = Profile.from_dict(raw)

    assert profile.schema_version == 2
    assert profile.characters[0].hp == balance.MAX_CHARACTER_HP
    assert profile.last_activity == "2026-12-10T23:45:00Z"
    assert profile.characters[0].character_class == "artificer"
    assert profile.characters[0].appearance.facial_hair is None
    assert profile.to_dict() == raw

    encoded = json.dumps(profile.to_dict())
    reloaded = Profile.from_dict(json.loads(encoded))
    assert reloaded == profile


def test_empty_profile_valid_with_null_active_character() -> None:
    profile = Profile(
        profile_id="prof_empty",
        created_at="2026-12-10T23:00:00Z",
        updated_at="2026-12-10T23:00:00Z",
    )
    round_tripped = Profile.from_dict(profile.to_dict())
    assert round_tripped == profile
    assert round_tripped.active_character_id is None
    assert round_tripped.characters == []


@pytest.mark.parametrize("ancestry", balance.ALLOWED_ANCESTRIES)
def test_character_accepts_all_eleven_settled_ancestries(ancestry: str) -> None:
    char = Character(
        id=f"char_{ancestry}",
        name="Tester",
        character_class="scholar",
        ancestry=ancestry,
        created_at="2026-12-10T23:00:00Z",
    )
    assert Character.from_dict(char.to_dict()) == char


def test_character_rejects_invalid_ancestry_and_class() -> None:
    with pytest.raises(ModelValidationError) as exc_anc:
        Character(
            id="char_bad",
            name="Tester",
            character_class="scholar",
            ancestry="vampire",
            created_at="2026-12-10T23:00:00Z",
        )
    assert exc_anc.value.code == "INVALID_ANCESTRY"

    with pytest.raises(ModelValidationError) as exc_cls:
        Character(
            id="char_bad2",
            name="Tester",
            character_class="necromancer",
            ancestry="human",
            created_at="2026-12-10T23:00:00Z",
        )
    assert exc_cls.value.code == "INVALID_CLASS"


def test_appearance_allows_all_nulls_and_rejects_extra_or_long_fields() -> None:
    empty_app = Appearance()
    assert Appearance.from_dict(empty_app.to_dict()) == empty_app

    bad_extra = empty_app.to_dict()
    bad_extra["wings"] = "feathered"  # type: ignore[index]
    with pytest.raises(ModelValidationError) as exc_extra:
        Appearance.from_dict(bad_extra)
    assert exc_extra.value.code == "EXTRA_FIELDS_NOT_ALLOWED"

    with pytest.raises(ModelValidationError) as exc_long:
        Appearance(height="x" * (balance.APPEARANCE_MAX_LENGTHS["height"] + 1))
    assert exc_long.value.code == "TOO_LONG"


def test_from_dict_rejects_missing_and_extra_keys_on_profile_and_character() -> None:
    missing_key = _sample_profile_dict()
    del missing_key["gold"]
    with pytest.raises(ModelValidationError) as exc_missing:
        Profile.from_dict(missing_key)
    assert exc_missing.value.code == "MISSING_REQUIRED_FIELD"

    extra_profile_key = _sample_profile_dict()
    extra_profile_key["bypass_verification"] = True
    with pytest.raises(ModelValidationError) as exc_extra:
        Profile.from_dict(extra_profile_key)
    assert exc_extra.value.code == "EXTRA_FIELDS_NOT_ALLOWED"

    extra_char_key = _sample_profile_dict()
    extra_char_key["characters"][0]["bonus_xp"] = 9999
    with pytest.raises(ModelValidationError) as exc_char_extra:
        Profile.from_dict(extra_char_key)
    assert exc_char_extra.value.code == "EXTRA_FIELDS_NOT_ALLOWED"


def test_strict_int_rejects_booleans_and_floats() -> None:
    for bad_gold in (True, False, 15.5, "1500", -1):
        raw = _sample_profile_dict()
        raw["gold"] = bad_gold
        with pytest.raises(ModelValidationError):
            Profile.from_dict(raw)

    raw_bool_level = _sample_profile_dict()
    raw_bool_level["characters"][0]["level"] = True
    with pytest.raises(ModelValidationError) as exc:
        Profile.from_dict(raw_bool_level)
    assert exc.value.code == "INVALID_TYPE"


def test_control_characters_and_naive_timestamps_rejected() -> None:
    with pytest.raises(ModelValidationError) as exc_ctrl:
        Character(
            id="char_ctrl",
            name="Lyra\nInject",
            character_class="artificer",
            ancestry="elf",
            created_at="2026-12-10T23:00:00Z",
        )
    assert exc_ctrl.value.code == "INVALID_CHARACTERS"

    with pytest.raises(ModelValidationError) as exc_ts:
        ActiveQuest(quest_id="forge_install", started_at="2026-12-10T23:00:00")
    assert exc_ts.value.code == "INVALID_TIMESTAMP"


def test_profile_cross_field_invariants() -> None:
    # Active character ID pointing to nonexistent character
    bad_active = _sample_profile_dict()
    bad_active["active_character_id"] = "char_does_not_exist"
    with pytest.raises(ModelValidationError) as exc_active:
        Profile.from_dict(bad_active)
    assert exc_active.value.code == "INVALID_ACTIVE_CHARACTER"

    # Case-insensitive duplicate character names
    dup_names = _sample_profile_dict()
    dup_names["unlocked_slots"] = 2
    second = copy.deepcopy(dup_names["characters"][0])
    second["id"] = "char_02"
    second["name"] = "lyra"
    dup_names["characters"].append(second)
    with pytest.raises(ModelValidationError) as exc_dup:
        Profile.from_dict(dup_names)
    assert exc_dup.value.code == "DUPLICATE_NAME"

    # Party size exceeding unlocked_slots
    too_many = _sample_profile_dict()
    too_many["unlocked_slots"] = 1
    second_valid = copy.deepcopy(too_many["characters"][0])
    second_valid["id"] = "char_02"
    second_valid["name"] = "Bram"
    too_many["characters"].append(second_valid)
    with pytest.raises(ModelValidationError) as exc_slots:
        Profile.from_dict(too_many)
    assert exc_slots.value.code == "EXCEEDS_UNLOCKED_SLOTS"


def test_completed_quest_and_bounty_and_inventory_models() -> None:
    with pytest.raises(ModelValidationError) as exc_mode:
        CompletedQuestRecord(
            completed_at="2026-12-10T23:20:00Z",
            character_id="char_1",
            verification_mode="llm_trust_me",
            base_xp=100,
            bonus_xp=0,
            effective_xp=100,
            gold_awarded=300,
        )
    assert exc_mode.value.code == "INVALID_VERIFICATION_MODE"

    with pytest.raises(ModelValidationError) as exc_xp_mismatch:
        CompletedQuestRecord(
            completed_at="2026-12-10T23:20:00Z",
            character_id="char_1",
            verification_mode="structured_evidence",
            base_xp=100,
            bonus_xp=5,
            effective_xp=999,
            gold_awarded=300,
        )
    assert exc_xp_mismatch.value.code == "INCONSISTENT_XP_RECORD"

    with pytest.raises(ModelValidationError):
        InventoryEntry(item_id="item_1", quantity=0, acquired_at="2026-12-10T23:00:00Z")

    bounty = BountyRecord(
        quest_id="bounty_benchmark_model",
        target_key="qwen2.5:7b",
        completed_at="2026-12-10T23:00:00Z",
        character_id="char_1",
        base_xp=150,
        bonus_xp=7,
        effective_xp=157,
        gold_awarded=450,
    )
    assert BountyRecord.from_dict(bounty.to_dict()) == bounty
    assert bounty.xp_awarded == 157

    prefs = Preferences(concise_mode=True)
    assert Preferences.from_dict(prefs.to_dict()) == prefs
    with pytest.raises(ModelValidationError):
        Preferences.from_dict({"concise_mode": "yes"})


def test_engine_event_and_action_result_round_trip_and_immutability() -> None:
    event = EngineEvent(
        event_type="QUEST_COMPLETED",
        message="Completed Install Harness (+100 XP, +300g).",
        data={"quest_id": "forge_install_harness", "xp_awarded": 100},
    )
    result = ActionResult(
        ok=True,
        code="OK",
        message="Quest completed.",
        events=(event,),
        data={"profile_level": 2},
    )
    as_dict = result.to_dict()
    restored = ActionResult.from_dict(as_dict)
    assert restored == result

    with pytest.raises(TypeError):
        event.data["xp_awarded"] = 9999  # type: ignore[index]

    with pytest.raises(ModelValidationError):
        ActionResult.from_dict({"ok": "true", "code": "OK", "message": "x", "events": [], "data": {}})
