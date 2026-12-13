"""Deterministic character creation builder, suggestions, and randomizer.

Supports name, class, gender, ancestry (exact 11 settled values), and the 7
settled appearance fields, with curated suggestions, per-field skip, per-field
randomize, and full-character randomize via an injectable seeded RNG.

New characters always start at Level 1 with 0 XP; no caller may pass starting
level or XP.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping
from enum import Enum
from types import MappingProxyType

from local_legends.engine import balance
from local_legends.engine.models import Appearance, Character, EquippedGear, ModelValidationError


class FieldDirective(Enum):
    """Explicit creation directives for skipping or randomizing a field."""

    SKIP = "skip"
    RANDOMIZE = "randomize"


SKIP = FieldDirective.SKIP
RANDOMIZE = FieldDirective.RANDOMIZE


# Curated suggestions (all classes and ancestries are sourced exclusively from balance.py).
_NAME_SUGGESTIONS: tuple[str, ...] = (
    "Lyra",
    "Bram",
    "Kaelen",
    "Tessa",
    "Orin",
    "Sera",
    "Dorian",
    "Nyx",
    "Rowan",
    "Mira",
    "Thorn",
    "Vex",
)

_GENDER_SUGGESTIONS: tuple[str, ...] = (
    "female",
    "male",
    "non-binary",
    "agender",
    "unspecified",
)

_APPEARANCE_SUGGESTIONS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "height": ("short", "compact", "average", "tall", "towering"),
        "build": ("slender", "wiry", "athletic", "stocky", "broad-shouldered"),
        "skin": (
            "fair",
            "warm olive",
            "warm bronze",
            "deep umber",
            "ash gray",
            "copper-scaled",
            "moss green",
        ),
        "hair": (
            "silver braided",
            "cropped obsidian",
            "auburn waves",
            "copper curls",
            "snow-white",
            "bald",
        ),
        "eyes": ("amber", "emerald", "steel gray", "obsidian", "hazel", "glowing violet"),
        "makeup": (
            "none",
            "kohl eyeliner",
            "subtle shimmer",
            "arcane cheek runes",
            "crimson lip tint",
        ),
        "facial_hair": (
            "none",
            "stubble",
            "trimmed beard",
            "braided beard",
            "handlebar mustache",
            "neat goatee",
        ),
    }
)

_ANCESTRY_SKIN_SUGGESTIONS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "dragonborn": ("bronze-scaled", "obsidian-scaled", "silver-scaled", "crimson-scaled"),
        "goblin": ("moss green", "ochre", "slate gray", "olive green"),
        "orc": ("forest green", "ash gray", "slate green", "bronze-gray"),
        "half-orc": ("olive-gray", "warm bronze", "ash-tinted", "sage green"),
        "tiefling": ("crimson", "dusky violet", "warm bronze", "charcoal"),
    }
)

_DEFAULT_SKIP_ANCESTRY = "human"


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _sanitize_required_text(
    value: object,
    *,
    field_name: str,
    min_length: int,
    max_length: int,
) -> str:
    if not isinstance(value, str):
        raise ModelValidationError(
            f"{field_name} must be a string.",
            code="INVALID_TYPE",
            field=field_name,
        )
    if _has_control_chars(value):
        raise ModelValidationError(
            f"{field_name} must not contain control characters.",
            code="INVALID_CHARACTERS",
            field=field_name,
        )
    cleaned = value.strip()
    if len(cleaned) < min_length:
        raise ModelValidationError(
            f"{field_name} must be at least {min_length} character(s).",
            code="INVALID_NAME" if field_name == "character.name" else "EMPTY_STRING",
            field=field_name,
        )
    if len(cleaned) > max_length:
        raise ModelValidationError(
            f"{field_name} must be at most {max_length} character(s).",
            code="TOO_LONG",
            field=field_name,
        )
    return cleaned


def _sanitize_optional_text(
    value: object,
    *,
    field_name: str,
    max_length: int,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ModelValidationError(
            f"{field_name} must be a string or None.",
            code="INVALID_TYPE",
            field=field_name,
        )
    if _has_control_chars(value):
        raise ModelValidationError(
            f"{field_name} must not contain control characters.",
            code="INVALID_CHARACTERS",
            field=field_name,
        )
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise ModelValidationError(
            f"{field_name} must be at most {max_length} character(s).",
            code="TOO_LONG",
            field=field_name,
        )
    return cleaned


def _normalized_existing_names(existing_names: Iterable[str] | None) -> set[str]:
    if existing_names is None:
        return set()
    return {name.strip().casefold() for name in existing_names if name.strip()}


def _pick_unique_name(rng: random.Random, taken: set[str]) -> str:
    available = [name for name in _NAME_SUGGESTIONS if name.casefold() not in taken]
    if available:
        return rng.choice(available)
    base = rng.choice(_NAME_SUGGESTIONS)
    suffix = 2
    while f"{base} {suffix}".casefold() in taken:
        suffix += 1
    return f"{base} {suffix}"


def _generate_character_id(rng: random.Random) -> str:
    return f"char_{rng.getrandbits(64):016x}"


def get_creation_suggestions(*, ancestry: str | None = None) -> dict[str, tuple[str, ...]]:
    """Return curated creation suggestions for every character creation field."""
    skin_pool = (
        _ANCESTRY_SKIN_SUGGESTIONS.get(ancestry, _APPEARANCE_SUGGESTIONS["skin"])
        if ancestry is not None
        else _APPEARANCE_SUGGESTIONS["skin"]
    )
    suggestions: dict[str, tuple[str, ...]] = {
        "name": _NAME_SUGGESTIONS,
        "class": balance.ALLOWED_CLASSES,
        "gender": _GENDER_SUGGESTIONS,
        "ancestry": balance.ALLOWED_ANCESTRIES,
    }
    for attr in balance.APPEARANCE_FIELDS:
        suggestions[attr] = skin_pool if attr == "skin" else _APPEARANCE_SUGGESTIONS[attr]
    return suggestions


def get_field_suggestions(field_name: str, *, ancestry: str | None = None) -> tuple[str, ...]:
    """Return curated suggestions for a single character creation field."""
    all_suggestions = get_creation_suggestions(ancestry=ancestry)
    if field_name not in all_suggestions:
        raise ModelValidationError(
            f"Unknown character creation field {field_name!r}.",
            code="UNKNOWN_FIELD",
            field=field_name,
        )
    return all_suggestions[field_name]


def randomize_field(
    field_name: str,
    *,
    rng: random.Random | None = None,
    existing_names: Iterable[str] | None = None,
    ancestry: str | None = None,
) -> str:
    """Deterministically randomize a single character creation field using rng."""
    gen = rng if rng is not None else random.Random()
    if field_name == "name":
        return _pick_unique_name(gen, _normalized_existing_names(existing_names))
    pool = get_field_suggestions(field_name, ancestry=ancestry)
    return gen.choice(pool)


def build_character(
    *,
    created_at: str,
    name: str | FieldDirective = SKIP,
    character_class: str | FieldDirective = SKIP,
    gender: str | None | FieldDirective = SKIP,
    ancestry: str | FieldDirective = SKIP,
    appearance: Mapping[str, str | None | FieldDirective] | FieldDirective | None = None,
    existing_names: Iterable[str] | None = None,
    character_id: str | None = None,
    rng: random.Random | None = None,
) -> Character:
    """Deterministically build a new Level 1 (0 XP) Character.

    - Supports explicit values, per-field SKIP, and per-field RANDOMIZE.
    - Enforces case-insensitive name uniqueness against `existing_names`.
    - Never accepts starting `xp` or `level`; new characters always start at
      `balance.STARTING_CHARACTER_LEVEL` (1) and `balance.STARTING_CHARACTER_XP` (0).
    """
    gen = rng if rng is not None else random.Random()
    taken_names = _normalized_existing_names(existing_names)

    # 1. Ancestry (resolved before appearance so skin randomization can use ancestry)
    if ancestry is SKIP:
        resolved_ancestry = _DEFAULT_SKIP_ANCESTRY
    elif ancestry is RANDOMIZE:
        resolved_ancestry = randomize_field("ancestry", rng=gen)
    else:
        resolved_ancestry = _sanitize_required_text(
            ancestry,
            field_name="character.ancestry",
            min_length=1,
            max_length=32,
        ).casefold()
        if resolved_ancestry not in balance.ALLOWED_ANCESTRIES:
            raise ModelValidationError(
                f"Invalid ancestry {ancestry!r}. Allowed: {', '.join(balance.ALLOWED_ANCESTRIES)}.",
                code="INVALID_ANCESTRY",
                field="character.ancestry",
            )

    # 2. Class (always validated against provisional list in balance.py)
    if character_class is SKIP:
        resolved_class = balance.ALLOWED_CLASSES[0]
    elif character_class is RANDOMIZE:
        resolved_class = randomize_field("class", rng=gen)
    else:
        resolved_class = _sanitize_required_text(
            character_class,
            field_name="character.class",
            min_length=1,
            max_length=32,
        ).casefold()
        if resolved_class not in balance.ALLOWED_CLASSES:
            raise ModelValidationError(
                f"Invalid class {character_class!r}. Allowed: {', '.join(balance.ALLOWED_CLASSES)}.",
                code="INVALID_CLASS",
                field="character.class",
            )

    # 3. Name (sanitized, unique case-insensitively within party)
    if name is SKIP or name is RANDOMIZE:
        resolved_name = _pick_unique_name(gen, taken_names)
    else:
        resolved_name = _sanitize_required_text(
            name,
            field_name="character.name",
            min_length=balance.MIN_NAME_LENGTH,
            max_length=balance.MAX_NAME_LENGTH,
        )
        if resolved_name.casefold() in taken_names:
            raise ModelValidationError(
                f"Character name {resolved_name!r} is already used in this party.",
                code="DUPLICATE_NAME",
                field="character.name",
            )

    # 4. Gender (optional; SKIP -> None, RANDOMIZE -> curated suggestion)
    if gender is SKIP or gender is None:
        resolved_gender: str | None = None
    elif gender is RANDOMIZE:
        resolved_gender = randomize_field("gender", rng=gen)
    else:
        resolved_gender = _sanitize_optional_text(
            gender,
            field_name="character.gender",
            max_length=balance.MAX_GENDER_LENGTH,
        )

    # 5. Appearance (exact 7 fields; supports SKIP, RANDOMIZE, None, or per-field map)
    resolved_appearance_values: dict[str, str | None] = {}
    if appearance is None or appearance is SKIP:
        for attr in balance.APPEARANCE_FIELDS:
            resolved_appearance_values[attr] = None
    elif appearance is RANDOMIZE:
        for attr in balance.APPEARANCE_FIELDS:
            resolved_appearance_values[attr] = randomize_field(
                attr, rng=gen, ancestry=resolved_ancestry
            )
    elif isinstance(appearance, Mapping):
        allowed_appearance_keys = frozenset(balance.APPEARANCE_FIELDS)
        extra_keys = sorted(set(appearance.keys()) - allowed_appearance_keys)
        if extra_keys:
            raise ModelValidationError(
                f"Unexpected appearance field(s): {', '.join(extra_keys)}.",
                code="EXTRA_FIELDS_NOT_ALLOWED",
                field=f"appearance.{extra_keys[0]}",
            )
        for attr in balance.APPEARANCE_FIELDS:
            raw_val = appearance.get(attr, SKIP)
            if raw_val is SKIP or raw_val is None:
                resolved_appearance_values[attr] = None
            elif raw_val is RANDOMIZE:
                resolved_appearance_values[attr] = randomize_field(
                    attr, rng=gen, ancestry=resolved_ancestry
                )
            else:
                resolved_appearance_values[attr] = _sanitize_optional_text(
                    raw_val,
                    field_name=f"appearance.{attr}",
                    max_length=balance.APPEARANCE_MAX_LENGTHS[attr],
                )
    else:
        raise ModelValidationError(
            "character.appearance must be a mapping, FieldDirective, or None.",
            code="INVALID_TYPE",
            field="character.appearance",
        )

    resolved_id = (
        _sanitize_required_text(
            character_id,
            field_name="character.id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        if character_id is not None
        else _generate_character_id(gen)
    )

    return Character(
        id=resolved_id,
        name=resolved_name,
        character_class=resolved_class,
        gender=resolved_gender,
        ancestry=resolved_ancestry,
        appearance=Appearance(**resolved_appearance_values),
        xp=balance.STARTING_CHARACTER_XP,
        level=balance.STARTING_CHARACTER_LEVEL,
        equipped=EquippedGear(),
        created_at=created_at,
    )


def randomize_character(
    *,
    created_at: str,
    existing_names: Iterable[str] | None = None,
    character_id: str | None = None,
    rng: random.Random | None = None,
) -> Character:
    """Create a fully randomized Level 1 (0 XP) Character using an injectable RNG."""
    return build_character(
        created_at=created_at,
        name=RANDOMIZE,
        character_class=RANDOMIZE,
        gender=RANDOMIZE,
        ancestry=RANDOMIZE,
        appearance=RANDOMIZE,
        existing_names=existing_names,
        character_id=character_id,
        rng=rng,
    )


__all__ = [
    "FieldDirective",
    "RANDOMIZE",
    "SKIP",
    "build_character",
    "get_creation_suggestions",
    "get_field_suggestions",
    "randomize_character",
    "randomize_field",
]
