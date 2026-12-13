"""Unit tests for Milestone 3 — XP curve, gold economy, leveling, and reconciliation."""

from __future__ import annotations

import copy
import random

import pytest

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.models import Character, ModelValidationError, Profile
from local_legends.engine.party import add_character, profile_level, switch_active_character
from local_legends.engine.progression import (
    LevelProgress,
    _award_quest_reward,
    cumulative_xp_for_level,
    level_for_xp,
    xp_for_next_level,
    xp_progress_in_current_level,
)

T0 = "2026-12-10T23:00:00Z"
T1 = "2026-12-10T23:15:00Z"


def _make_profile_with_char(name: str = "Lyra", char_id: str = "c1") -> Profile:
    prof = Profile(profile_id="prof_prog", created_at=T0, updated_at=T0)
    char = build_character(
        created_at=T0,
        character_id=char_id,
        name=name,
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry="elf",
        rng=random.Random(1),
    )
    res = add_character(prof, char)
    assert res.ok is True
    return prof


@pytest.mark.parametrize(
    ("level", "expected_cumulative", "expected_next_delta"),
    [
        (1, 0, 100),
        (2, 100, 110),
        (5, 460, 140),
        (10, 1260, 190),
        (25, 5160, 340),
        (50, 16660, 590),
        (75, 34410, 840),
        (100, 58410, 1090),
    ],
)
def test_spec_xp_curve_checkpoints_exact(
    level: int,
    expected_cumulative: int,
    expected_next_delta: int,
) -> None:
    assert cumulative_xp_for_level(level) == expected_cumulative
    assert xp_for_next_level(level) == expected_next_delta
    assert level_for_xp(expected_cumulative) == level


@pytest.mark.parametrize("level", [2, 3, 5, 10, 25, 50, 75, 100, 150])
def test_level_threshold_boundaries_minus_one_exact_plus_one(level: int) -> None:
    threshold = cumulative_xp_for_level(level)
    assert level_for_xp(threshold - 1) == level - 1
    assert level_for_xp(threshold) == level
    assert level_for_xp(threshold + 1) == level


def test_level_for_xp_exact_inverse_across_wide_range_including_above_100() -> None:
    levels = list(range(1, 301)) + [500, 1_000, 5_000, 50_000, 250_000]
    for n in levels:
        cum = cumulative_xp_for_level(n)
        assert level_for_xp(cum) == n
        if n > 1:
            assert level_for_xp(cum - 1) == n - 1
        assert level_for_xp(cum + xp_for_next_level(n) - 1) == n


def test_xp_progress_in_current_level_semantics() -> None:
    assert xp_progress_in_current_level(0) == LevelProgress(
        level=1, xp_into_level=0, xp_for_next=100, xp_remaining=100, total_xp=0
    )
    assert xp_progress_in_current_level(99) == LevelProgress(
        level=1, xp_into_level=99, xp_for_next=100, xp_remaining=1, total_xp=99
    )
    assert xp_progress_in_current_level(100) == LevelProgress(
        level=2, xp_into_level=0, xp_for_next=110, xp_remaining=110, total_xp=100
    )
    # SPEC.md / TESTING.md LVL-03: 450 XP -> Level 4 (floor 330), 120 / 130 toward Lv 5.
    assert xp_progress_in_current_level(450) == LevelProgress(
        level=4, xp_into_level=120, xp_for_next=130, xp_remaining=10, total_xp=450
    )
    assert xp_progress_in_current_level(5159) == LevelProgress(
        level=24, xp_into_level=329, xp_for_next=330, xp_remaining=1, total_xp=5159
    )
    assert xp_progress_in_current_level(5160) == LevelProgress(
        level=25, xp_into_level=0, xp_for_next=340, xp_remaining=340, total_xp=5160
    )


@pytest.mark.parametrize("bad_level", [0, -1, -100, True, False, 1.0, 2.5, "5", None])
def test_level_functions_reject_invalid_inputs(bad_level: object) -> None:
    with pytest.raises((ModelValidationError, ValueError)):
        xp_for_next_level(bad_level)  # type: ignore[arg-type]

    with pytest.raises((ModelValidationError, ValueError)):
        cumulative_xp_for_level(bad_level)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_xp", [-1, -500, True, False, 0.0, 100.5, "100", None])
def test_xp_functions_reject_invalid_inputs(bad_xp: object) -> None:
    with pytest.raises((ModelValidationError, ValueError)):
        level_for_xp(bad_xp)  # type: ignore[arg-type]

    with pytest.raises((ModelValidationError, ValueError)):
        xp_progress_in_current_level(bad_xp)  # type: ignore[arg-type]


def test_award_quest_reward_multi_level_jump_and_gold_conversion() -> None:
    prof = _make_profile_with_char("Lyra", "c1")

    res = _award_quest_reward(prof, 450, updated_at=T1)
    assert res.ok is True
    assert res.code == "REWARD_AWARDED"
    assert prof.characters[0].xp == 450
    assert prof.characters[0].level == 4
    assert prof.gold == 450 * balance.GOLD_PER_XP == 1350
    assert prof.lifetime_xp == 450
    assert prof.updated_at == T1
    assert profile_level(prof) == 4
    assert prof.unlocked_slots == 1

    event_types = [ev.event_type for ev in res.events]
    assert event_types == ["REWARD_AWARDED", "LEVEL_UP"]
    level_up = res.events[1]
    assert level_up.data["old_level"] == 1
    assert level_up.data["new_level"] == 4
    assert level_up.data["levels_gained"] == 3
    assert res.data["xp_into_level"] == 120
    assert res.data["xp_for_next"] == 130


def test_award_quest_reward_active_character_only_inactive_unchanged() -> None:
    prof = _make_profile_with_char("Lyra", "c1")
    # Level Lyra to 25 (5160 XP) so Slot 2 unlocks.
    assert _award_quest_reward(prof, 5160).ok is True

    bram = build_character(
        created_at=T0,
        character_id="c2",
        name="Bram",
        character_class=balance.ALLOWED_CLASSES[1],
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof, bram).ok is True
    assert switch_active_character(prof, "c2").ok is True

    lyra_before = copy.deepcopy(prof.characters[0])
    res = _award_quest_reward(prof, 250)
    assert res.ok is True

    # Inactive character (Lyra) is completely untouched.
    assert prof.characters[0] == lyra_before
    # Active character (Bram) receives the XP and levels up (250 XP -> Level 3).
    assert prof.characters[1].xp == 250
    assert prof.characters[1].level == 3
    # Shared wallet & lifetime XP accumulate across active switches.
    assert prof.lifetime_xp == 5160 + 250 == 5410
    assert prof.gold == 5410 * balance.GOLD_PER_XP == 16230


def test_party_slot_unlock_events_across_25_50_75_100_party_rotation() -> None:
    prof = _make_profile_with_char("Hero1", "c1")
    xp_to_25 = cumulative_xp_for_level(25)
    assert xp_to_25 == 5160

    expected_milestones = [
        ("c1", 25, 2, 5160, 15480),
        ("c2", 50, 3, 10320, 30960),
        ("c3", 75, 4, 15480, 46440),
        ("c4", 100, 5, 20640, 61920),
    ]

    for idx, (cid, threshold, slot_num, expected_cum_xp, expected_gold) in enumerate(
        expected_milestones, start=1
    ):
        if idx > 1:
            recruit = build_character(
                created_at=T0,
                character_id=cid,
                name=f"Hero{idx}",
                character_class=balance.ALLOWED_CLASSES[idx % len(balance.ALLOWED_CLASSES)],
                ancestry="human",
                rng=random.Random(idx),
            )
            assert add_character(prof, recruit).ok is True
            assert switch_active_character(prof, cid).ok is True

        res = _award_quest_reward(prof, xp_to_25)
        assert res.ok is True
        assert prof.lifetime_xp == expected_cum_xp
        assert prof.gold == expected_gold
        assert profile_level(prof) == threshold
        assert prof.unlocked_slots == slot_num

        unlock_events = [ev for ev in res.events if ev.event_type == "PARTY_SLOT_UNLOCKED"]
        assert len(unlock_events) == 1
        assert unlock_events[0].data["threshold"] == threshold
        assert unlock_events[0].data["slot_number"] == slot_num

    # Recruit 5th member -> Profile Level 101; leveling them further emits NO slot-6 unlock.
    hero5 = build_character(
        created_at=T0,
        character_id="c5",
        name="Hero5",
        character_class="ranger",
        ancestry="goblin",
        rng=random.Random(5),
    )
    assert add_character(prof, hero5).ok is True
    assert switch_active_character(prof, "c5").ok is True
    res_extra = _award_quest_reward(prof, xp_to_25)
    assert res_extra.ok is True
    assert profile_level(prof) == 125
    assert prof.unlocked_slots == balance.MAX_PARTY_SIZE == 5
    assert not [ev for ev in res_extra.events if ev.event_type == "PARTY_SLOT_UNLOCKED"]


def test_single_large_award_crossing_multiple_party_thresholds() -> None:
    prof = _make_profile_with_char("SoloMain", "c1")
    res = _award_quest_reward(prof, cumulative_xp_for_level(50))
    assert res.ok is True
    assert prof.characters[0].level == 50
    assert prof.unlocked_slots == 3
    unlock_events = [ev for ev in res.events if ev.event_type == "PARTY_SLOT_UNLOCKED"]
    assert [ev.data["threshold"] for ev in unlock_events] == [25, 50]
    assert [ev.data["slot_number"] for ev in unlock_events] == [2, 3]


def test_award_validation_errors_cause_zero_state_mutation() -> None:
    # 1. Empty party
    empty_prof = Profile(profile_id="prof_empty", created_at=T0, updated_at=T0)
    snap_empty = copy.deepcopy(empty_prof)
    res_empty = _award_quest_reward(empty_prof, 100)
    assert res_empty.ok is False
    assert res_empty.code == "EMPTY_PARTY"
    assert empty_prof == snap_empty

    # 2. Missing / dangling active_character_id
    dangling = _make_profile_with_char("Lyra", "c1")
    dangling.active_character_id = "char_ghost"
    snap_dangling = copy.deepcopy(dangling)
    res_dangling = _award_quest_reward(dangling, 100)
    assert res_dangling.ok is False
    assert res_dangling.code == "NO_ACTIVE_CHARACTER"
    assert dangling == snap_dangling

    # 3. Invalid XP amounts (0, negative, bool, float, string)
    prof = _make_profile_with_char("Lyra", "c1")
    snap = copy.deepcopy(prof)
    for bad_xp in (0, -1, -250, True, False, 100.0, "100", None):
        res_bad = _award_quest_reward(prof, bad_xp)  # type: ignore[arg-type]
        assert res_bad.ok is False
        assert res_bad.code == "INVALID_XP_AMOUNT"
        assert prof == snap

    # 4. Invalid timestamp
    res_ts = _award_quest_reward(prof, 100, updated_at="not-a-timestamp")
    assert res_ts.ok is False
    assert res_ts.code == "INVALID_TIMESTAMP"
    assert prof == snap

    # 5. Invalid profile object
    res_prof = _award_quest_reward("not_a_profile", 100)  # type: ignore[arg-type]
    assert res_prof.ok is False
    assert res_prof.code == "INVALID_PROFILE"


def test_xp_derived_level_wins_when_stored_level_disagrees() -> None:
    # Case A: Tampered UP stored level (xp=0 -> true Level 1, stored level=99).
    prof_up = Profile(
        profile_id="prof_tampered_lvl",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=5,
        characters=[
            Character(
                id="c1",
                name="Lyra",
                character_class="artificer",
                ancestry="elf",
                xp=0,
                level=99,
                created_at=T0,
            )
        ],
    )
    res_up = _award_quest_reward(prof_up, 100)
    assert res_up.ok is True
    assert prof_up.characters[0].xp == 100
    assert prof_up.characters[0].level == 2
    assert prof_up.unlocked_slots == 1
    assert res_up.data["reconciled_from_level"] == 99
    assert res_up.data["old_level"] == 1
    assert res_up.data["new_level"] == 2
    assert [ev.event_type for ev in res_up.events] == [
        "LEVEL_RECONCILED",
        "REWARD_AWARDED",
        "LEVEL_UP",
    ]

    # Case B: Stale DOWN stored level (xp=460 -> true Level 5, stored level=1).
    # Adding +100 XP -> 560 XP (still Level 5): reconciles to 5 without false LEVEL_UP.
    prof_down = Profile(
        profile_id="prof_stale_lvl",
        created_at=T0,
        updated_at=T0,
        active_character_id="c1",
        unlocked_slots=1,
        characters=[
            Character(
                id="c1",
                name="Bram",
                character_class="scholar",
                ancestry="dwarf",
                xp=460,
                level=1,
                created_at=T0,
            )
        ],
    )
    res_down = _award_quest_reward(prof_down, 100)
    assert res_down.ok is True
    assert prof_down.characters[0].xp == 560
    assert prof_down.characters[0].level == 5
    assert res_down.data["reconciled_from_level"] == 1
    assert res_down.data["old_level"] == 5
    assert res_down.data["new_level"] == 5
    assert [ev.event_type for ev in res_down.events] == [
        "LEVEL_RECONCILED",
        "REWARD_AWARDED",
    ]
