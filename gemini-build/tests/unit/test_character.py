"""Unit tests for Milestone 2 Task 2.1 — character creation, suggestions, and randomizer."""

from __future__ import annotations

import inspect
import random

import pytest

from local_legends.engine import balance
from local_legends.engine.character import (
    RANDOMIZE,
    SKIP,
    build_character,
    get_creation_suggestions,
    get_field_suggestions,
    randomize_character,
    randomize_field,
)
from local_legends.engine.models import ModelValidationError

CREATED_AT = "2026-12-10T23:00:00Z"


def test_build_character_with_explicit_valid_fields() -> None:
    char = build_character(
        created_at=CREATED_AT,
        character_id="char_lyra",
        name="  Lyra  ",
        character_class="Artificer",
        gender="  female ",
        ancestry="ELF",
        appearance={
            "height": "tall",
            "build": "slender",
            "skin": "warm bronze",
            "hair": "silver braided",
            "eyes": "amber",
            "makeup": "subtle shimmer",
            "facial_hair": "none",
        },
    )

    assert char.id == "char_lyra"
    assert char.name == "Lyra"
    assert char.character_class == "artificer"
    assert char.gender == "female"
    assert char.ancestry == "elf"
    assert char.appearance.height == "tall"
    assert char.appearance.build == "slender"
    assert char.appearance.skin == "warm bronze"
    assert char.appearance.hair == "silver braided"
    assert char.appearance.eyes == "amber"
    assert char.appearance.makeup == "subtle shimmer"
    assert char.appearance.facial_hair == "none"
    assert char.level == balance.STARTING_CHARACTER_LEVEL == 1
    assert char.xp == balance.STARTING_CHARACTER_XP == 0


@pytest.mark.parametrize("ancestry", balance.ALLOWED_ANCESTRIES)
def test_build_character_accepts_all_eleven_settled_ancestries(ancestry: str) -> None:
    char = build_character(
        created_at=CREATED_AT,
        name="Scout",
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry=ancestry,
        rng=random.Random(1),
    )
    assert char.ancestry == ancestry
    assert char.level == 1
    assert char.xp == 0


def test_build_character_rejects_invalid_ancestry_and_class() -> None:
    with pytest.raises(ModelValidationError) as exc_anc:
        build_character(
            created_at=CREATED_AT,
            name="Scout",
            character_class="artificer",
            ancestry="cyborg",
        )
    assert exc_anc.value.code == "INVALID_ANCESTRY"

    with pytest.raises(ModelValidationError) as exc_cls:
        build_character(
            created_at=CREATED_AT,
            name="Scout",
            character_class="wizard",
            ancestry="human",
        )
    assert exc_cls.value.code == "INVALID_CLASS"


def test_curated_suggestions_cover_all_fields_and_use_balance_classes() -> None:
    suggestions = get_creation_suggestions()
    expected_fields = {"name", "class", "gender", "ancestry", *balance.APPEARANCE_FIELDS}
    assert set(suggestions.keys()) == expected_fields
    assert all(len(options) > 0 for options in suggestions.values())

    # Classes and ancestries must come directly from balance.py (single source of truth).
    assert suggestions["class"] == balance.ALLOWED_CLASSES
    assert suggestions["ancestry"] == balance.ALLOWED_ANCESTRIES

    dragonborn_skin = get_field_suggestions("skin", ancestry="dragonborn")
    assert any("scaled" in opt for opt in dragonborn_skin)

    with pytest.raises(ModelValidationError) as exc:
        get_field_suggestions("wings")
    assert exc.value.code == "UNKNOWN_FIELD"


def test_per_field_skip_and_mixed_appearance_directives() -> None:
    char = build_character(
        created_at=CREATED_AT,
        name=SKIP,
        character_class=SKIP,
        gender=SKIP,
        ancestry=SKIP,
        appearance={
            "height": "compact",
            "build": SKIP,
            "skin": RANDOMIZE,
            "hair": None,
            "eyes": "   ",
            "makeup": SKIP,
            "facial_hair": RANDOMIZE,
        },
        rng=random.Random(42),
    )

    assert char.name
    assert char.character_class == balance.ALLOWED_CLASSES[0]
    assert char.gender is None
    assert char.ancestry == "human"
    assert char.appearance.height == "compact"
    assert char.appearance.build is None
    assert char.appearance.skin in get_field_suggestions("skin", ancestry="human")
    assert char.appearance.hair is None
    assert char.appearance.eyes is None
    assert char.appearance.makeup is None
    assert char.appearance.facial_hair in get_field_suggestions("facial_hair")


def test_per_field_and_full_character_randomize_are_seeded_deterministic() -> None:
    first = randomize_character(created_at=CREATED_AT, rng=random.Random(1337))
    second = randomize_character(created_at=CREATED_AT, rng=random.Random(1337))
    assert first == second

    assert first.ancestry in balance.ALLOWED_ANCESTRIES
    assert first.character_class in balance.ALLOWED_CLASSES
    assert first.gender in get_field_suggestions("gender")
    assert first.level == 1
    assert first.xp == 0
    for attr in balance.APPEARANCE_FIELDS:
        assert getattr(first.appearance, attr) is not None

    field_a = randomize_field("eyes", rng=random.Random(99))
    field_b = randomize_field("eyes", rng=random.Random(99))
    assert field_a == field_b


def test_name_uniqueness_case_insensitive_and_randomizer_avoids_collisions() -> None:
    with pytest.raises(ModelValidationError) as exc:
        build_character(
            created_at=CREATED_AT,
            name="  lyra  ",
            character_class="scholar",
            ancestry="human",
            existing_names=["Lyra", "Bram"],
        )
    assert exc.value.code == "DUPLICATE_NAME"

    # Even if every curated name is already taken, randomizer still produces a unique name.
    all_curated = list(get_field_suggestions("name"))
    unique_char = randomize_character(
        created_at=CREATED_AT,
        existing_names=all_curated,
        rng=random.Random(7),
    )
    assert unique_char.name.casefold() not in {n.casefold() for n in all_curated}


def test_string_sanitization_rejects_control_chars_blank_and_oversized_inputs() -> None:
    with pytest.raises(ModelValidationError) as exc_blank:
        build_character(created_at=CREATED_AT, name="   ")
    assert exc_blank.value.code == "INVALID_NAME"

    with pytest.raises(ModelValidationError) as exc_ctrl:
        build_character(created_at=CREATED_AT, name="Lyra\nEvil")
    assert exc_ctrl.value.code == "INVALID_CHARACTERS"

    with pytest.raises(ModelValidationError) as exc_app_ctrl:
        build_character(
            created_at=CREATED_AT,
            name="Lyra",
            appearance={"hair": "silver\x00braided"},
        )
    assert exc_app_ctrl.value.code == "INVALID_CHARACTERS"

    with pytest.raises(ModelValidationError) as exc_long:
        build_character(
            created_at=CREATED_AT,
            name="A" * (balance.MAX_NAME_LENGTH + 1),
        )
    assert exc_long.value.code == "TOO_LONG"

    with pytest.raises(ModelValidationError) as exc_extra_app:
        build_character(
            created_at=CREATED_AT,
            name="Lyra",
            appearance={"wings": "feathered"},
        )
    assert exc_extra_app.value.code == "EXTRA_FIELDS_NOT_ALLOWED"


def test_callers_cannot_set_starting_level_or_xp() -> None:
    build_params = set(inspect.signature(build_character).parameters.keys())
    rand_params = set(inspect.signature(randomize_character).parameters.keys())

    for forbidden in ("xp", "level", "gold"):
        assert forbidden not in build_params
        assert forbidden not in rand_params

    with pytest.raises(TypeError):
        build_character(created_at=CREATED_AT, name="Lyra", xp=500)  # type: ignore[call-arg]

    with pytest.raises(TypeError):
        build_character(created_at=CREATED_AT, name="Lyra", level=25)  # type: ignore[call-arg]

    with pytest.raises(TypeError):
        randomize_character(created_at=CREATED_AT, level=10)  # type: ignore[call-arg]
