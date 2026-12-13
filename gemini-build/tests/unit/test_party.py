"""Unit tests for Milestone 2 Task 2.2 — party management, unlock derivation, and switching."""

from __future__ import annotations

import random

import pytest

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.models import Character, Profile
from local_legends.engine.party import (
    add_character,
    can_recruit,
    get_active_character,
    profile_level,
    switch_active_character,
    unlocked_slots_for_level,
    unlocked_slots_for_profile,
)

T0 = "2026-12-10T23:00:00Z"
T1 = "2026-12-10T23:10:00Z"


def _empty_profile() -> Profile:
    return Profile(
        profile_id="prof_test",
        created_at=T0,
        updated_at=T0,
    )


def _new_recruit(name: str, char_id: str, ancestry: str = "human") -> Character:
    return build_character(
        created_at=T0,
        character_id=char_id,
        name=name,
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry=ancestry,
        rng=random.Random(1),
    )


def _leveled_member(name: str, char_id: str, level: int) -> Character:
    """Test helper constructing an existing leveled Character fixture."""
    return Character(
        id=char_id,
        name=name,
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry="elf",
        xp=0 if level == 1 else 1000,
        level=level,
        created_at=T0,
    )


@pytest.mark.parametrize(
    ("total_level", "expected_slots"),
    [
        (0, 1),
        (1, 1),
        (24, 1),
        (25, 2),
        (49, 2),
        (50, 3),
        (74, 3),
        (75, 4),
        (99, 4),
        (100, 5),
        (125, 5),
        (500, 5),
    ],
)
def test_unlocked_slots_thresholds_and_cap(total_level: int, expected_slots: int) -> None:
    assert unlocked_slots_for_level(total_level) == expected_slots


def test_profile_level_sums_all_party_members() -> None:
    prof = _empty_profile()
    assert profile_level(prof) == 0

    prof.characters = [_leveled_member("Lyra", "c1", 25)]
    prof.active_character_id = "c1"
    assert profile_level(prof) == 25

    prof.characters.append(_leveled_member("Bram", "c2", 12))
    prof.characters.append(_leveled_member("Sera", "c3", 1))
    assert profile_level(prof) == 38


def test_tampered_stored_unlocked_slots_is_never_trusted() -> None:
    # Tampered UP: Level 1 character claims 5 unlocked slots in saved profile.
    prof_tampered_up = Profile(
        profile_id="prof_tampered_up",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=5,
        characters=[_new_recruit("Lyra", "c1")],
    )
    assert profile_level(prof_tampered_up) == 1
    assert unlocked_slots_for_profile(prof_tampered_up) == 1
    assert can_recruit(prof_tampered_up) is False

    res = add_character(prof_tampered_up, _new_recruit("Bram", "c2"))
    assert res.ok is False
    assert res.code == "NO_UNLOCKED_SLOT"
    assert len(prof_tampered_up.characters) == 1

    # Tampered/stale DOWN: Level 25 character still has stale unlocked_slots=1.
    prof_stale_down = Profile(
        profile_id="prof_stale_down",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=1,
        characters=[_leveled_member("Lyra", "c1", 25)],
    )
    assert unlocked_slots_for_profile(prof_stale_down) == 2
    assert can_recruit(prof_stale_down) is True

    res_ok = add_character(prof_stale_down, _new_recruit("Bram", "c2"), updated_at=T1)
    assert res_ok.ok is True
    assert len(prof_stale_down.characters) == 2
    assert prof_stale_down.unlocked_slots == 2
    assert profile_level(prof_stale_down) == 26


def test_first_character_recruitment_and_slot_locking_before_25() -> None:
    prof = _empty_profile()
    assert can_recruit(prof) is True

    c1 = _new_recruit("Lyra", "c1", ancestry="elf")
    res1 = add_character(prof, c1, updated_at=T1)
    assert res1.ok is True
    assert res1.code == "CHARACTER_ADDED"
    assert prof.active_character_id == "c1"
    assert get_active_character(prof) == c1
    assert profile_level(prof) == 1
    assert can_recruit(prof) is False

    # Cannot recruit 2nd member at Profile Level 24.
    prof.characters[0].level = 24
    assert unlocked_slots_for_profile(prof) == 1
    assert can_recruit(prof) is False
    res_blocked = add_character(prof, _new_recruit("Bram", "c2"))
    assert res_blocked.ok is False
    assert res_blocked.code == "NO_UNLOCKED_SLOT"
    assert len(prof.characters) == 1


def test_recruitment_at_25_50_75_100_and_plus_one_profile_level_bump() -> None:
    prof = _empty_profile()
    assert add_character(prof, _new_recruit("One", "c1")).ok is True

    # Hit Profile Level 25 -> Slot 2 unlocks -> recruit Lv1 bumps Profile Level 25 -> 26.
    prof.characters[0].level = 25
    assert unlocked_slots_for_profile(prof) == 2
    res2 = add_character(prof, _new_recruit("Two", "c2"))
    assert res2.ok is True
    assert profile_level(prof) == 26
    assert res2.data["profile_level"] == 26
    assert can_recruit(prof) is False

    # Bring Two to 25 -> Profile Level 50 -> Slot 3 unlocks -> recruit Lv1 bumps 50 -> 51.
    prof.characters[1].level = 25
    assert profile_level(prof) == 50
    assert unlocked_slots_for_profile(prof) == 3
    res3 = add_character(prof, _new_recruit("Three", "c3"))
    assert res3.ok is True
    assert profile_level(prof) == 51
    assert can_recruit(prof) is False

    # Bring Three to 25 -> Profile Level 75 -> Slot 4 unlocks -> recruit Lv1 bumps 75 -> 76.
    prof.characters[2].level = 25
    assert profile_level(prof) == 75
    assert unlocked_slots_for_profile(prof) == 4
    res4 = add_character(prof, _new_recruit("Four", "c4"))
    assert res4.ok is True
    assert profile_level(prof) == 76
    assert can_recruit(prof) is False

    # Bring Four to 25 -> Profile Level 100 -> Slot 5 unlocks -> recruit Lv1 bumps 100 -> 101.
    prof.characters[3].level = 25
    assert profile_level(prof) == 100
    assert unlocked_slots_for_profile(prof) == 5
    res5 = add_character(prof, _new_recruit("Five", "c5"))
    assert res5.ok is True
    assert profile_level(prof) == 101
    assert len(prof.characters) == 5
    assert can_recruit(prof) is False

    # Even if Five hits 25 (Profile Level 125), 6th character is rejected (max party 5).
    prof.characters[4].level = 25
    assert profile_level(prof) == 125
    assert unlocked_slots_for_profile(prof) == 5
    res6 = add_character(prof, _new_recruit("Six", "c6"))
    assert res6.ok is False
    assert res6.code == "MAX_PARTY_REACHED"
    assert len(prof.characters) == 5


def test_deferred_recruitment_unlocks_multiple_slots_cleanly() -> None:
    prof = Profile(
        profile_id="prof_deferred",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=1,
        characters=[_leveled_member("SoloMain", "c1", 50)],
    )
    assert profile_level(prof) == 50
    assert unlocked_slots_for_profile(prof) == 3
    assert can_recruit(prof) is True

    assert add_character(prof, _new_recruit("RecruitA", "c2")).ok is True
    assert profile_level(prof) == 51
    assert can_recruit(prof) is True

    assert add_character(prof, _new_recruit("RecruitB", "c3")).ok is True
    assert profile_level(prof) == 52
    assert can_recruit(prof) is False

    res_fourth = add_character(prof, _new_recruit("RecruitC", "c4"))
    assert res_fourth.ok is False
    assert res_fourth.code == "NO_UNLOCKED_SLOT"


def test_add_character_rejects_non_level_one_and_duplicates() -> None:
    prof = Profile(
        profile_id="prof_guards",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=2,
        characters=[_leveled_member("Lyra", "c1", 25)],
    )

    # Reject pre-leveled recruit.
    pre_leveled = _leveled_member("Cheater", "c2", 5)
    res_lvl = add_character(prof, pre_leveled)
    assert res_lvl.ok is False
    assert res_lvl.code == "INVALID_STARTING_STATE"

    # Reject recruit with non-zero starting XP.
    nonzero_xp = Character(
        id="c2",
        name="CheaterXP",
        character_class="artificer",
        ancestry="human",
        xp=50,
        level=1,
        created_at=T0,
    )
    res_xp = add_character(prof, nonzero_xp)
    assert res_xp.ok is False
    assert res_xp.code == "INVALID_STARTING_STATE"

    # Reject duplicate character ID.
    dup_id = _new_recruit("Bram", "c1")
    res_id = add_character(prof, dup_id)
    assert res_id.ok is False
    assert res_id.code == "DUPLICATE_CHARACTER_ID"

    # Reject case-insensitive duplicate name.
    dup_name = _new_recruit("LYRA", "c2")
    res_name = add_character(prof, dup_name)
    assert res_name.ok is False
    assert res_name.code == "DUPLICATE_NAME"

    assert len(prof.characters) == 1


def test_switch_active_character_and_unknown_character_rejection() -> None:
    prof = Profile(
        profile_id="prof_switch",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=2,
        characters=[_leveled_member("Lyra", "c1", 25)],
    )
    c2 = _new_recruit("Bram", "c2", ancestry="dwarf")
    assert add_character(prof, c2).ok is True

    # Adding c2 keeps c1 active until explicitly switched.
    assert prof.active_character_id == "c1"

    # Switching to already-active character is a clean idempotent no-op.
    res_same = switch_active_character(prof, "c1")
    assert res_same.ok is True
    assert res_same.code == "ALREADY_ACTIVE"

    # Switch to c2.
    res_sw = switch_active_character(prof, "c2", updated_at=T1)
    assert res_sw.ok is True
    assert res_sw.code == "ACTIVE_CHARACTER_SWITCHED"
    assert prof.active_character_id == "c2"
    assert get_active_character(prof) == c2
    assert prof.updated_at == T1
    assert prof.characters[0].level == 25
    assert prof.characters[1].level == 1

    # Switch to nonexistent character fails cleanly without mutating state.
    res_missing = switch_active_character(prof, "char_does_not_exist")
    assert res_missing.ok is False
    assert res_missing.code == "UNKNOWN_CHARACTER_ID"
    assert prof.active_character_id == "c2"
    assert res_missing.data["valid_character_ids"] == ["c1", "c2"]

    # Switch with empty or non-string ID fails cleanly.
    res_blank = switch_active_character(prof, "   ")
    assert res_blank.ok is False
    assert res_blank.code == "INVALID_CHARACTER_ID"
