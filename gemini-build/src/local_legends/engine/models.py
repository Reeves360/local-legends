"""Core deterministic domain models and strict serialization for Local Legends.

All models enforce strict type checking, reject unknown keys on deserialization,
and perform zero I/O or Hermes interaction.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, ClassVar

from local_legends.engine import balance


class ModelValidationError(ValueError):
    """Raised when domain model construction or deserialization fails validation."""

    def __init__(self, message: str, *, code: str = "INVALID_MODEL", field: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.field = field


def _require_mapping(value: Any, *, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ModelValidationError(
            f"{field_name} must be an object/mapping.",
            code="INVALID_TYPE",
            field=field_name,
        )
    return value


def _reject_unknown_keys(
    data: Mapping[str, Any],
    *,
    allowed_keys: frozenset[str],
    context: str,
) -> None:
    extra = sorted(set(data.keys()) - allowed_keys)
    if extra:
        raise ModelValidationError(
            f"Unexpected key(s) in {context}: {', '.join(extra)}.",
            code="EXTRA_FIELDS_NOT_ALLOWED",
            field=f"{context}.{extra[0]}",
        )


def _require_keys(
    data: Mapping[str, Any],
    *,
    required_keys: frozenset[str],
    context: str,
) -> None:
    missing = sorted(required_keys - set(data.keys()))
    if missing:
        raise ModelValidationError(
            f"Missing required key(s) in {context}: {', '.join(missing)}.",
            code="MISSING_REQUIRED_FIELD",
            field=f"{context}.{missing[0]}",
        )


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _require_bool(value: Any, *, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ModelValidationError(
            f"{field_name} must be a boolean.",
            code="INVALID_TYPE",
            field=field_name,
        )
    return value


def _require_int(
    value: Any,
    *,
    field_name: str,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ModelValidationError(
            f"{field_name} must be an integer.",
            code="INVALID_TYPE",
            field=field_name,
        )
    if minimum is not None and value < minimum:
        raise ModelValidationError(
            f"{field_name} must be >= {minimum} (got {value}).",
            code="OUT_OF_RANGE",
            field=field_name,
        )
    if maximum is not None and value > maximum:
        raise ModelValidationError(
            f"{field_name} must be <= {maximum} (got {value}).",
            code="OUT_OF_RANGE",
            field=field_name,
        )
    return value


def _require_string(
    value: Any,
    *,
    field_name: str,
    min_length: int = 1,
    max_length: int | None = None,
    allow_whitespace_only: bool = False,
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
    if not allow_whitespace_only and min_length > 0 and not value.strip():
        raise ModelValidationError(
            f"{field_name} must not be empty or whitespace-only.",
            code="EMPTY_STRING",
            field=field_name,
        )
    if len(value) < min_length:
        raise ModelValidationError(
            f"{field_name} must be at least {min_length} character(s).",
            code="TOO_SHORT",
            field=field_name,
        )
    if max_length is not None and len(value) > max_length:
        raise ModelValidationError(
            f"{field_name} must be at most {max_length} character(s).",
            code="TOO_LONG",
            field=field_name,
        )
    return value


def _optional_string(
    value: Any,
    *,
    field_name: str,
    max_length: int,
) -> str | None:
    if value is None:
        return None
    return _require_string(
        value,
        field_name=field_name,
        min_length=0,
        max_length=max_length,
        allow_whitespace_only=True,
    )


def _require_iso_timestamp(value: Any, *, field_name: str) -> str:
    raw = _require_string(value, field_name=field_name, min_length=10, max_length=64)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ModelValidationError(
            f"{field_name} must be a valid ISO-8601 timestamp (got {raw!r}).",
            code="INVALID_TIMESTAMP",
            field=field_name,
        ) from exc
    if parsed.tzinfo is None:
        raise ModelValidationError(
            f"{field_name} must include timezone information (e.g. 'Z' or '+00:00').",
            code="INVALID_TIMESTAMP",
            field=field_name,
        )
    return raw


@dataclass(slots=True)
class Appearance:
    """Character appearance details covering the exact 7 settled V1 fields."""

    height: str | None = None
    build: str | None = None
    skin: str | None = None
    hair: str | None = None
    eyes: str | None = None
    makeup: str | None = None
    facial_hair: str | None = None

    _KEYS: ClassVar[frozenset[str]] = frozenset(balance.APPEARANCE_FIELDS)

    def __post_init__(self) -> None:
        for attr in balance.APPEARANCE_FIELDS:
            val = getattr(self, attr)
            _optional_string(
                val,
                field_name=f"appearance.{attr}",
                max_length=balance.APPEARANCE_MAX_LENGTHS[attr],
            )

    def to_dict(self) -> dict[str, str | None]:
        return {attr: getattr(self, attr) for attr in balance.APPEARANCE_FIELDS}

    @classmethod
    def from_dict(cls, data: Any) -> Appearance:
        mapping = _require_mapping(data, field_name="appearance")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="appearance")
        _require_keys(mapping, required_keys=cls._KEYS, context="appearance")
        return cls(
            height=mapping["height"],
            build=mapping["build"],
            skin=mapping["skin"],
            hair=mapping["hair"],
            eyes=mapping["eyes"],
            makeup=mapping["makeup"],
            facial_hair=mapping["facial_hair"],
        )


@dataclass(slots=True)
class EquippedGear:
    """Per-character equipped item IDs by slot."""

    weapon: str | None = None
    trinket: str | None = None
    cloak: str | None = None
    title: str | None = None

    _KEYS: ClassVar[frozenset[str]] = frozenset(balance.EQUIPMENT_SLOTS)

    def __post_init__(self) -> None:
        for slot in balance.EQUIPMENT_SLOTS:
            val = getattr(self, slot)
            if val is not None:
                _require_string(
                    val,
                    field_name=f"equipped.{slot}",
                    min_length=1,
                    max_length=balance.MAX_ID_LENGTH,
                )

    def to_dict(self) -> dict[str, str | None]:
        return {slot: getattr(self, slot) for slot in balance.EQUIPMENT_SLOTS}

    @classmethod
    def from_dict(cls, data: Any) -> EquippedGear:
        mapping = _require_mapping(data, field_name="equipped")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="equipped")
        _require_keys(mapping, required_keys=cls._KEYS, context="equipped")
        return cls(
            weapon=mapping["weapon"],
            trinket=mapping["trinket"],
            cloak=mapping["cloak"],
            title=mapping["title"],
        )


@dataclass(slots=True)
class Character:
    """A playable adventurer belonging to a player's party."""

    id: str
    name: str
    character_class: str
    ancestry: str
    created_at: str
    gender: str | None = None
    appearance: Appearance = field(default_factory=Appearance)
    xp: int = balance.STARTING_CHARACTER_XP
    level: int = balance.STARTING_CHARACTER_LEVEL
    hp: int = balance.MAX_CHARACTER_HP
    equipped: EquippedGear = field(default_factory=EquippedGear)

    _KEYS: ClassVar[frozenset[str]] = frozenset(
        {
            "id",
            "name",
            "class",
            "gender",
            "ancestry",
            "appearance",
            "xp",
            "level",
            "hp",
            "equipped",
            "created_at",
        }
    )

    def __post_init__(self) -> None:
        _require_string(
            self.id,
            field_name="character.id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_string(
            self.name,
            field_name="character.name",
            min_length=balance.MIN_NAME_LENGTH,
            max_length=balance.MAX_NAME_LENGTH,
        )
        cls_val = _require_string(
            self.character_class,
            field_name="character.class",
            min_length=1,
            max_length=32,
        )
        if cls_val not in balance.ALLOWED_CLASSES:
            raise ModelValidationError(
                f"Invalid class {cls_val!r}. Allowed: {', '.join(balance.ALLOWED_CLASSES)}.",
                code="INVALID_CLASS",
                field="character.class",
            )
        ancestry_val = _require_string(
            self.ancestry,
            field_name="character.ancestry",
            min_length=1,
            max_length=32,
        )
        if ancestry_val not in balance.ALLOWED_ANCESTRIES:
            raise ModelValidationError(
                f"Invalid ancestry {ancestry_val!r}. Allowed: {', '.join(balance.ALLOWED_ANCESTRIES)}.",
                code="INVALID_ANCESTRY",
                field="character.ancestry",
            )
        _optional_string(
            self.gender,
            field_name="character.gender",
            max_length=balance.MAX_GENDER_LENGTH,
        )
        if not isinstance(self.appearance, Appearance):
            raise ModelValidationError(
                "character.appearance must be an Appearance instance.",
                code="INVALID_TYPE",
                field="character.appearance",
            )
        _require_int(self.xp, field_name="character.xp", minimum=0)
        _require_int(
            self.level,
            field_name="character.level",
            minimum=balance.STARTING_CHARACTER_LEVEL,
        )
        _require_int(
            self.hp,
            field_name="character.hp",
            minimum=balance.HP_FAINTED_THRESHOLD,
            maximum=balance.MAX_CHARACTER_HP,
        )
        if not isinstance(self.equipped, EquippedGear):
            raise ModelValidationError(
                "character.equipped must be an EquippedGear instance.",
                code="INVALID_TYPE",
                field="character.equipped",
            )
        _require_iso_timestamp(self.created_at, field_name="character.created_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "class": self.character_class,
            "gender": self.gender,
            "ancestry": self.ancestry,
            "appearance": self.appearance.to_dict(),
            "xp": self.xp,
            "level": self.level,
            "hp": self.hp,
            "equipped": self.equipped.to_dict(),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Character:
        mapping = _require_mapping(data, field_name="character")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="character")
        _require_keys(mapping, required_keys=cls._KEYS, context="character")
        return cls(
            id=mapping["id"],
            name=mapping["name"],
            character_class=mapping["class"],
            gender=mapping["gender"],
            ancestry=mapping["ancestry"],
            appearance=Appearance.from_dict(mapping["appearance"]),
            xp=mapping["xp"],
            level=mapping["level"],
            hp=mapping["hp"],
            equipped=EquippedGear.from_dict(mapping["equipped"]),
            created_at=mapping["created_at"],
        )


@dataclass(slots=True)
class InventoryEntry:
    """An owned item entry in the profile's shared inventory."""

    item_id: str
    quantity: int
    acquired_at: str

    _KEYS: ClassVar[frozenset[str]] = frozenset({"item_id", "quantity", "acquired_at"})

    def __post_init__(self) -> None:
        _require_string(
            self.item_id,
            field_name="inventory_entry.item_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_int(self.quantity, field_name="inventory_entry.quantity", minimum=1)
        _require_iso_timestamp(self.acquired_at, field_name="inventory_entry.acquired_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "quantity": self.quantity,
            "acquired_at": self.acquired_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> InventoryEntry:
        mapping = _require_mapping(data, field_name="inventory_entry")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="inventory_entry")
        _require_keys(mapping, required_keys=cls._KEYS, context="inventory_entry")
        return cls(
            item_id=mapping["item_id"],
            quantity=mapping["quantity"],
            acquired_at=mapping["acquired_at"],
        )


@dataclass(slots=True)
class ActiveQuest:
    """A quest currently accepted by the player."""

    quest_id: str
    started_at: str

    _KEYS: ClassVar[frozenset[str]] = frozenset({"quest_id", "started_at"})

    def __post_init__(self) -> None:
        _require_string(
            self.quest_id,
            field_name="active_quest.quest_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_iso_timestamp(self.started_at, field_name="active_quest.started_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "quest_id": self.quest_id,
            "started_at": self.started_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> ActiveQuest:
        mapping = _require_mapping(data, field_name="active_quest")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="active_quest")
        _require_keys(mapping, required_keys=cls._KEYS, context="active_quest")
        return cls(
            quest_id=mapping["quest_id"],
            started_at=mapping["started_at"],
        )


@dataclass(slots=True)
class CompletedQuestRecord:
    """Audit record for a completed one-time profile-scoped quest."""

    completed_at: str
    character_id: str
    verification_mode: str
    base_xp: int
    bonus_xp: int
    effective_xp: int
    gold_awarded: int

    _KEYS: ClassVar[frozenset[str]] = frozenset(
        {
            "completed_at",
            "character_id",
            "verification_mode",
            "base_xp",
            "bonus_xp",
            "effective_xp",
            "gold_awarded",
        }
    )

    @property
    def xp_awarded(self) -> int:
        """Total XP credited to the active character (alias for `effective_xp`)."""
        return self.effective_xp

    def __post_init__(self) -> None:
        _require_iso_timestamp(self.completed_at, field_name="completed_quest.completed_at")
        _require_string(
            self.character_id,
            field_name="completed_quest.character_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        mode = _require_string(
            self.verification_mode,
            field_name="completed_quest.verification_mode",
            min_length=1,
            max_length=40,
        )
        if mode not in balance.ALLOWED_VERIFICATION_MODES:
            raise ModelValidationError(
                f"Invalid verification_mode {mode!r}.",
                code="INVALID_VERIFICATION_MODE",
                field="completed_quest.verification_mode",
            )
        _require_int(self.base_xp, field_name="completed_quest.base_xp", minimum=0)
        _require_int(self.bonus_xp, field_name="completed_quest.bonus_xp", minimum=0)
        _require_int(self.effective_xp, field_name="completed_quest.effective_xp", minimum=0)
        if self.effective_xp != self.base_xp + self.bonus_xp:
            raise ModelValidationError(
                "completed_quest.effective_xp must equal base_xp + bonus_xp.",
                code="INCONSISTENT_XP_RECORD",
                field="completed_quest.effective_xp",
            )
        _require_int(self.gold_awarded, field_name="completed_quest.gold_awarded", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "completed_at": self.completed_at,
            "character_id": self.character_id,
            "verification_mode": self.verification_mode,
            "base_xp": self.base_xp,
            "bonus_xp": self.bonus_xp,
            "effective_xp": self.effective_xp,
            "gold_awarded": self.gold_awarded,
        }

    @classmethod
    def from_dict(cls, data: Any) -> CompletedQuestRecord:
        mapping = _require_mapping(data, field_name="completed_quest")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="completed_quest")
        _require_keys(mapping, required_keys=cls._KEYS, context="completed_quest")
        return cls(
            completed_at=mapping["completed_at"],
            character_id=mapping["character_id"],
            verification_mode=mapping["verification_mode"],
            base_xp=mapping["base_xp"],
            bonus_xp=mapping["bonus_xp"],
            effective_xp=mapping["effective_xp"],
            gold_awarded=mapping["gold_awarded"],
        )


@dataclass(slots=True)
class BountyRecord:
    """Audit record for a completed repeatable lab bounty."""

    quest_id: str
    target_key: str
    completed_at: str
    character_id: str
    base_xp: int
    bonus_xp: int
    effective_xp: int
    gold_awarded: int

    _KEYS: ClassVar[frozenset[str]] = frozenset(
        {
            "quest_id",
            "target_key",
            "completed_at",
            "character_id",
            "base_xp",
            "bonus_xp",
            "effective_xp",
            "gold_awarded",
        }
    )

    @property
    def xp_awarded(self) -> int:
        """Total XP credited to the active character (alias for `effective_xp`)."""
        return self.effective_xp

    def __post_init__(self) -> None:
        _require_string(
            self.quest_id,
            field_name="bounty_record.quest_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_string(
            self.target_key,
            field_name="bounty_record.target_key",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_iso_timestamp(self.completed_at, field_name="bounty_record.completed_at")
        _require_string(
            self.character_id,
            field_name="bounty_record.character_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_int(self.base_xp, field_name="bounty_record.base_xp", minimum=0)
        _require_int(self.bonus_xp, field_name="bounty_record.bonus_xp", minimum=0)
        _require_int(self.effective_xp, field_name="bounty_record.effective_xp", minimum=0)
        if self.effective_xp != self.base_xp + self.bonus_xp:
            raise ModelValidationError(
                "bounty_record.effective_xp must equal base_xp + bonus_xp.",
                code="INCONSISTENT_XP_RECORD",
                field="bounty_record.effective_xp",
            )
        _require_int(self.gold_awarded, field_name="bounty_record.gold_awarded", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "quest_id": self.quest_id,
            "target_key": self.target_key,
            "completed_at": self.completed_at,
            "character_id": self.character_id,
            "base_xp": self.base_xp,
            "bonus_xp": self.bonus_xp,
            "effective_xp": self.effective_xp,
            "gold_awarded": self.gold_awarded,
        }

    @classmethod
    def from_dict(cls, data: Any) -> BountyRecord:
        mapping = _require_mapping(data, field_name="bounty_record")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="bounty_record")
        _require_keys(mapping, required_keys=cls._KEYS, context="bounty_record")
        return cls(
            quest_id=mapping["quest_id"],
            target_key=mapping["target_key"],
            completed_at=mapping["completed_at"],
            character_id=mapping["character_id"],
            base_xp=mapping["base_xp"],
            bonus_xp=mapping["bonus_xp"],
            effective_xp=mapping["effective_xp"],
            gold_awarded=mapping["gold_awarded"],
        )


@dataclass(slots=True)
class Preferences:
    """User display/interaction preferences persisted in the save file."""

    concise_mode: bool = False

    _KEYS: ClassVar[frozenset[str]] = frozenset({"concise_mode"})

    def __post_init__(self) -> None:
        _require_bool(self.concise_mode, field_name="preferences.concise_mode")

    def to_dict(self) -> dict[str, Any]:
        return {"concise_mode": self.concise_mode}

    @classmethod
    def from_dict(cls, data: Any) -> Preferences:
        mapping = _require_mapping(data, field_name="preferences")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="preferences")
        _require_keys(mapping, required_keys=cls._KEYS, context="preferences")
        return cls(concise_mode=mapping["concise_mode"])


@dataclass(slots=True)
class Profile:
    """Top-level persisted save state for a solo Local Legends player."""

    profile_id: str
    created_at: str
    updated_at: str
    last_activity: str | None = None
    schema_version: int = balance.CURRENT_SCHEMA_VERSION
    active_character_id: str | None = None
    gold: int = 0
    lifetime_xp: int = 0
    unlocked_slots: int = balance.STARTING_UNLOCKED_SLOTS
    characters: list[Character] = field(default_factory=list)
    inventory: list[InventoryEntry] = field(default_factory=list)
    active_quests: list[ActiveQuest] = field(default_factory=list)
    completed_quests: dict[str, CompletedQuestRecord] = field(default_factory=dict)
    bounty_completions: list[BountyRecord] = field(default_factory=list)
    preferences: Preferences = field(default_factory=Preferences)

    _KEYS: ClassVar[frozenset[str]] = frozenset(
        {
            "schema_version",
            "profile_id",
            "created_at",
            "updated_at",
            "last_activity",
            "active_character_id",
            "gold",
            "lifetime_xp",
            "unlocked_slots",
            "characters",
            "inventory",
            "active_quests",
            "completed_quests",
            "bounty_completions",
            "preferences",
        }
    )

    def __post_init__(self) -> None:
        _require_int(self.schema_version, field_name="profile.schema_version", minimum=1)
        _require_string(
            self.profile_id,
            field_name="profile.profile_id",
            min_length=1,
            max_length=balance.MAX_ID_LENGTH,
        )
        _require_iso_timestamp(self.created_at, field_name="profile.created_at")
        _require_iso_timestamp(self.updated_at, field_name="profile.updated_at")
        if self.last_activity is None:
            self.last_activity = self.updated_at
        _require_iso_timestamp(self.last_activity, field_name="profile.last_activity")
        _require_int(self.gold, field_name="profile.gold", minimum=0)
        _require_int(self.lifetime_xp, field_name="profile.lifetime_xp", minimum=0)
        _require_int(
            self.unlocked_slots,
            field_name="profile.unlocked_slots",
            minimum=balance.STARTING_UNLOCKED_SLOTS,
            maximum=balance.MAX_PARTY_SIZE,
        )

        if not isinstance(self.characters, list) or not all(
            isinstance(c, Character) for c in self.characters
        ):
            raise ModelValidationError(
                "profile.characters must be a list of Character instances.",
                code="INVALID_TYPE",
                field="profile.characters",
            )
        if len(self.characters) > balance.MAX_PARTY_SIZE:
            raise ModelValidationError(
                f"Party size {len(self.characters)} exceeds maximum {balance.MAX_PARTY_SIZE}.",
                code="MAX_PARTY_EXCEEDED",
                field="profile.characters",
            )
        if len(self.characters) > self.unlocked_slots:
            raise ModelValidationError(
                f"Party size {len(self.characters)} exceeds unlocked_slots {self.unlocked_slots}.",
                code="EXCEEDS_UNLOCKED_SLOTS",
                field="profile.characters",
            )

        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for char in self.characters:
            if char.id in seen_ids:
                raise ModelValidationError(
                    f"Duplicate character id {char.id!r}.",
                    code="DUPLICATE_CHARACTER_ID",
                    field="profile.characters",
                )
            seen_ids.add(char.id)
            normalized_name = char.name.strip().casefold()
            if normalized_name in seen_names:
                raise ModelValidationError(
                    f"Duplicate character name {char.name!r}.",
                    code="DUPLICATE_NAME",
                    field="profile.characters",
                )
            seen_names.add(normalized_name)

        if not self.characters:
            if self.active_character_id is not None:
                raise ModelValidationError(
                    "active_character_id must be None when party is empty.",
                    code="INVALID_ACTIVE_CHARACTER",
                    field="profile.active_character_id",
                )
        else:
            if self.active_character_id is None:
                if not any(c.hp <= balance.HP_FAINTED_THRESHOLD for c in self.characters):
                    raise ModelValidationError(
                        "active_character_id must reference an existing character in party.",
                        code="INVALID_ACTIVE_CHARACTER",
                        field="profile.active_character_id",
                    )
            else:
                if self.active_character_id not in seen_ids:
                    raise ModelValidationError(
                        "active_character_id must reference an existing character in party.",
                        code="INVALID_ACTIVE_CHARACTER",
                        field="profile.active_character_id",
                    )
                active_char = next(c for c in self.characters if c.id == self.active_character_id)
                if active_char.hp <= balance.HP_FAINTED_THRESHOLD:
                    raise ModelValidationError(
                        "Fainted character (0 HP) cannot be the active character.",
                        code="INVALID_ACTIVE_CHARACTER",
                        field="profile.active_character_id",
                    )

        if not isinstance(self.inventory, list) or not all(
            isinstance(entry, InventoryEntry) for entry in self.inventory
        ):
            raise ModelValidationError(
                "profile.inventory must be a list of InventoryEntry instances.",
                code="INVALID_TYPE",
                field="profile.inventory",
            )
        seen_item_ids: set[str] = set()
        for entry in self.inventory:
            if entry.item_id in seen_item_ids:
                raise ModelValidationError(
                    f"Duplicate inventory item_id {entry.item_id!r}.",
                    code="DUPLICATE_INVENTORY_ITEM",
                    field="profile.inventory",
                )
            seen_item_ids.add(entry.item_id)

        if not isinstance(self.active_quests, list) or not all(
            isinstance(q, ActiveQuest) for q in self.active_quests
        ):
            raise ModelValidationError(
                "profile.active_quests must be a list of ActiveQuest instances.",
                code="INVALID_TYPE",
                field="profile.active_quests",
            )
        seen_active_quests: set[str] = set()
        for quest in self.active_quests:
            if quest.quest_id in seen_active_quests:
                raise ModelValidationError(
                    f"Duplicate active quest_id {quest.quest_id!r}.",
                    code="DUPLICATE_ACTIVE_QUEST",
                    field="profile.active_quests",
                )
            seen_active_quests.add(quest.quest_id)

        if not isinstance(self.completed_quests, dict):
            raise ModelValidationError(
                "profile.completed_quests must be a dict mapping quest_id -> CompletedQuestRecord.",
                code="INVALID_TYPE",
                field="profile.completed_quests",
            )
        for quest_id, rec in self.completed_quests.items():
            _require_string(
                quest_id,
                field_name="profile.completed_quests.key",
                min_length=1,
                max_length=balance.MAX_ID_LENGTH,
            )
            if not isinstance(rec, CompletedQuestRecord):
                raise ModelValidationError(
                    f"completed_quests[{quest_id!r}] must be a CompletedQuestRecord.",
                    code="INVALID_TYPE",
                    field=f"profile.completed_quests.{quest_id}",
                )

        if not isinstance(self.bounty_completions, list) or not all(
            isinstance(b, BountyRecord) for b in self.bounty_completions
        ):
            raise ModelValidationError(
                "profile.bounty_completions must be a list of BountyRecord instances.",
                code="INVALID_TYPE",
                field="profile.bounty_completions",
            )

        if not isinstance(self.preferences, Preferences):
            raise ModelValidationError(
                "profile.preferences must be a Preferences instance.",
                code="INVALID_TYPE",
                field="profile.preferences",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_activity": self.last_activity,
            "active_character_id": self.active_character_id,
            "gold": self.gold,
            "lifetime_xp": self.lifetime_xp,
            "unlocked_slots": self.unlocked_slots,
            "characters": [char.to_dict() for char in self.characters],
            "inventory": [entry.to_dict() for entry in self.inventory],
            "active_quests": [quest.to_dict() for quest in self.active_quests],
            "completed_quests": {
                qid: rec.to_dict() for qid, rec in self.completed_quests.items()
            },
            "bounty_completions": [rec.to_dict() for rec in self.bounty_completions],
            "preferences": self.preferences.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Profile:
        mapping = _require_mapping(data, field_name="profile")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="profile")
        _require_keys(mapping, required_keys=cls._KEYS, context="profile")

        raw_characters = mapping["characters"]
        if not isinstance(raw_characters, list):
            raise ModelValidationError(
                "profile.characters must be a list.",
                code="INVALID_TYPE",
                field="profile.characters",
            )
        raw_inventory = mapping["inventory"]
        if not isinstance(raw_inventory, list):
            raise ModelValidationError(
                "profile.inventory must be a list.",
                code="INVALID_TYPE",
                field="profile.inventory",
            )
        raw_active_quests = mapping["active_quests"]
        if not isinstance(raw_active_quests, list):
            raise ModelValidationError(
                "profile.active_quests must be a list.",
                code="INVALID_TYPE",
                field="profile.active_quests",
            )
        raw_completed = _require_mapping(
            mapping["completed_quests"], field_name="profile.completed_quests"
        )
        raw_bounties = mapping["bounty_completions"]
        if not isinstance(raw_bounties, list):
            raise ModelValidationError(
                "profile.bounty_completions must be a list.",
                code="INVALID_TYPE",
                field="profile.bounty_completions",
            )

        active_char_id = mapping["active_character_id"]
        if active_char_id is not None:
            _require_string(
                active_char_id,
                field_name="profile.active_character_id",
                min_length=1,
                max_length=balance.MAX_ID_LENGTH,
            )

        return cls(
            schema_version=mapping["schema_version"],
            profile_id=mapping["profile_id"],
            created_at=mapping["created_at"],
            updated_at=mapping["updated_at"],
            last_activity=mapping["last_activity"],
            active_character_id=active_char_id,
            gold=mapping["gold"],
            lifetime_xp=mapping["lifetime_xp"],
            unlocked_slots=mapping["unlocked_slots"],
            characters=[Character.from_dict(item) for item in raw_characters],
            inventory=[InventoryEntry.from_dict(item) for item in raw_inventory],
            active_quests=[ActiveQuest.from_dict(item) for item in raw_active_quests],
            completed_quests={
                qid: CompletedQuestRecord.from_dict(rec)
                for qid, rec in raw_completed.items()
            },
            bounty_completions=[BountyRecord.from_dict(item) for item in raw_bounties],
            preferences=Preferences.from_dict(mapping["preferences"]),
        )


@dataclass(frozen=True, slots=True)
class EngineEvent:
    """Immutable deterministic event emitted by engine operations."""

    event_type: str
    message: str
    data: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    _KEYS: ClassVar[frozenset[str]] = frozenset({"event_type", "message", "data"})

    def __post_init__(self) -> None:
        _require_string(
            self.event_type,
            field_name="engine_event.event_type",
            min_length=1,
            max_length=64,
        )
        _require_string(
            self.message,
            field_name="engine_event.message",
            min_length=1,
            max_length=500,
        )
        mapping = _require_mapping(self.data, field_name="engine_event.data")
        object.__setattr__(self, "data", MappingProxyType(dict(mapping)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "message": self.message,
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, data: Any) -> EngineEvent:
        mapping = _require_mapping(data, field_name="engine_event")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="engine_event")
        _require_keys(mapping, required_keys=cls._KEYS, context="engine_event")
        return cls(
            event_type=mapping["event_type"],
            message=mapping["message"],
            data=mapping["data"],
        )


@dataclass(frozen=True, slots=True)
class ActionResult:
    """Immutable deterministic result returned by engine actions/commands."""

    ok: bool
    code: str
    message: str
    events: tuple[EngineEvent, ...] = ()
    data: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    _KEYS: ClassVar[frozenset[str]] = frozenset({"ok", "code", "message", "events", "data"})

    def __post_init__(self) -> None:
        _require_bool(self.ok, field_name="action_result.ok")
        _require_string(
            self.code,
            field_name="action_result.code",
            min_length=1,
            max_length=64,
        )
        _require_string(
            self.message,
            field_name="action_result.message",
            min_length=1,
            max_length=1000,
        )
        if not isinstance(self.events, tuple) or not all(
            isinstance(ev, EngineEvent) for ev in self.events
        ):
            raise ModelValidationError(
                "action_result.events must be a tuple of EngineEvent instances.",
                code="INVALID_TYPE",
                field="action_result.events",
            )
        mapping = _require_mapping(self.data, field_name="action_result.data")
        object.__setattr__(self, "data", MappingProxyType(dict(mapping)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "code": self.code,
            "message": self.message,
            "events": [ev.to_dict() for ev in self.events],
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, data: Any) -> ActionResult:
        mapping = _require_mapping(data, field_name="action_result")
        _reject_unknown_keys(mapping, allowed_keys=cls._KEYS, context="action_result")
        _require_keys(mapping, required_keys=cls._KEYS, context="action_result")
        raw_events = mapping["events"]
        if not isinstance(raw_events, list):
            raise ModelValidationError(
                "action_result.events must be a list.",
                code="INVALID_TYPE",
                field="action_result.events",
            )
        return cls(
            ok=mapping["ok"],
            code=mapping["code"],
            message=mapping["message"],
            events=tuple(EngineEvent.from_dict(ev) for ev in raw_events),
            data=mapping["data"],
        )


__all__ = [
    "ActionResult",
    "ActiveQuest",
    "Appearance",
    "BountyRecord",
    "Character",
    "CompletedQuestRecord",
    "EngineEvent",
    "EquippedGear",
    "InventoryEntry",
    "ModelValidationError",
    "Preferences",
    "Profile",
]
