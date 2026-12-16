"""Single source of truth for all Local Legends balancing and rule constants.

Every numeric tuning knob and enumerated rule lives here so playtest tuning
never requires editing game logic. All collection constants are immutable.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

# =============================================================================
# Settled Rules (Locked V1 Constraints)
# =============================================================================

GOLD_PER_XP: Final[int] = 3
MAX_PARTY_SIZE: Final[int] = 5
PARTY_UNLOCK_INTERVAL: Final[int] = 25
PARTY_UNLOCK_THRESHOLDS: Final[tuple[int, ...]] = (25, 50, 75, 100)

STARTING_CHARACTER_LEVEL: Final[int] = 1
STARTING_CHARACTER_XP: Final[int] = 0
STARTING_UNLOCKED_SLOTS: Final[int] = 1

CURRENT_SCHEMA_VERSION: Final[int] = 2

# Exact 11 settled V1 ancestries.
ALLOWED_ANCESTRIES: Final[tuple[str, ...]] = (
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

# Exact 7 settled V1 appearance fields.
APPEARANCE_FIELDS: Final[tuple[str, ...]] = (
    "height",
    "build",
    "skin",
    "hair",
    "eyes",
    "makeup",
    "facial_hair",
)

EQUIPMENT_SLOTS: Final[tuple[str, ...]] = (
    "weapon",
    "trinket",
    "cloak",
    "title",
)

CONSUMABLE_SLOT: Final[str] = "consumable"
SHOP_SLOTS: Final[tuple[str, ...]] = (*EQUIPMENT_SLOTS, CONSUMABLE_SLOT)

ALLOWED_VERIFICATION_MODES: Final[tuple[str, ...]] = (
    "automated_probe",
    "structured_evidence",
    "player_attestation",
)

ALLOWED_QUEST_TRACKS: Final[tuple[str, ...]] = (
    "forge",
    "models",
    "voice",
    "plugins",
    "benchmark",
    "bounty",
)

ALLOWED_CALLER_SOURCES: Final[tuple[str, ...]] = (
    "player",
    "llm",
    "system",
)

# Keys that must never be accepted from LLM tool payloads.
FORBIDDEN_LLM_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "xp",
        "gold",
        "level",
        "lifetime_xp",
        "unlocked_slots",
        "completed_quests",
        "bypass_verification",
        "force",
        "hp",
        "max_hp",
        "heal_amount",
        "last_activity",
    }
)

# =============================================================================
# Provisional Tuning Constants (Not Settled — Tunable After Playtesting)
# =============================================================================

# Provisional linear-step XP curve: delta_xp(L) = XP_BASE + XP_STEP * (L - 1).
XP_BASE: Final[int] = 100
XP_STEP: Final[int] = 10

# Provisional quest tier XP rewards (gold is always xp * GOLD_PER_XP).
QUEST_TIER_XP: Final[Mapping[str, int]] = MappingProxyType(
    {
        "tier_1": 100,
        "tier_2": 250,
        "tier_3": 450,
        "bounty": 150,
    }
)

# Provisional repeatable bounty daily cap (revisit with catalog size before M4).
MAX_DAILY_BOUNTIES: Final[int] = 5

# Provisional V1 classes (may be retuned after playtesting without touching logic).
ALLOWED_CLASSES: Final[tuple[str, ...]] = (
    "artificer",
    "scholar",
    "bard",
    "ranger",
    "sentinel",
    "alchemist",
)

# Provisional V1 Quartermaster Shop rarities, gold prices, XP bonus %, and cap.
ALLOWED_ITEM_RARITIES: Final[tuple[str, ...]] = (
    "common",
    "uncommon",
    "rare",
    "epic",
    "legendary",
    "mythic",
)

ITEM_RARITY_PRICES: Final[Mapping[str, int]] = MappingProxyType(
    {
        "common": 300,
        "uncommon": 900,
        "rare": 2400,
        "epic": 5400,
        "legendary": 10500,
        "mythic": 18000,
    }
)

ITEM_RARITY_XP_BONUS_PCT: Final[Mapping[str, int]] = MappingProxyType(
    {
        "common": 0,
        "uncommon": 2,
        "rare": 5,
        "epic": 8,
        "legendary": 10,
        "mythic": 12,
    }
)

MAX_EQUIPPED_XP_BONUS_PCT: Final[int] = 25

# Provisional HP Decay & Recovery Potion constants (tunable after playtesting).
MAX_CHARACTER_HP: Final[int] = 100
HP_DECAY_INTERVAL_HOURS: Final[int] = 24
HP_DECAY_PCT_PER_INTERVAL: Final[int] = 10
HP_TIRED_THRESHOLD_PCT: Final[int] = 40
HP_FAINTED_THRESHOLD: Final[int] = 0
POTION_ITEM_ID: Final[str] = "item_recovery_potion"
POTION_HEAL_PCT: Final[int] = 40
POTION_PRICE: Final[int] = 150
POTION_MAX_STACK: Final[int] = 99

# Namespaced command prefix until Hermes command routing (H-03) is verified.
COMMAND_NAMESPACE: Final[str] = "/legends"

# =============================================================================
# String & Field Validation Limits
# =============================================================================

MIN_NAME_LENGTH: Final[int] = 1
MAX_NAME_LENGTH: Final[int] = 40
MAX_GENDER_LENGTH: Final[int] = 32
MAX_ID_LENGTH: Final[int] = 128
MAX_COMMAND_LENGTH: Final[int] = 2048

APPEARANCE_MAX_LENGTHS: Final[Mapping[str, int]] = MappingProxyType(
    {
        "height": 40,
        "build": 40,
        "skin": 40,
        "hair": 60,
        "eyes": 40,
        "makeup": 60,
        "facial_hair": 60,
    }
)

__all__ = [
    "ALLOWED_ANCESTRIES",
    "ALLOWED_CALLER_SOURCES",
    "ALLOWED_CLASSES",
    "ALLOWED_ITEM_RARITIES",
    "ALLOWED_QUEST_TRACKS",
    "ALLOWED_VERIFICATION_MODES",
    "APPEARANCE_FIELDS",
    "APPEARANCE_MAX_LENGTHS",
    "COMMAND_NAMESPACE",
    "CONSUMABLE_SLOT",
    "CURRENT_SCHEMA_VERSION",
    "EQUIPMENT_SLOTS",
    "FORBIDDEN_LLM_FIELDS",
    "GOLD_PER_XP",
    "HP_DECAY_INTERVAL_HOURS",
    "HP_DECAY_PCT_PER_INTERVAL",
    "HP_FAINTED_THRESHOLD",
    "HP_TIRED_THRESHOLD_PCT",
    "ITEM_RARITY_PRICES",
    "ITEM_RARITY_XP_BONUS_PCT",
    "MAX_CHARACTER_HP",
    "MAX_COMMAND_LENGTH",
    "MAX_DAILY_BOUNTIES",
    "MAX_EQUIPPED_XP_BONUS_PCT",
    "MAX_GENDER_LENGTH",
    "MAX_ID_LENGTH",
    "MAX_NAME_LENGTH",
    "MAX_PARTY_SIZE",
    "MIN_NAME_LENGTH",
    "PARTY_UNLOCK_INTERVAL",
    "PARTY_UNLOCK_THRESHOLDS",
    "POTION_HEAL_PCT",
    "POTION_ITEM_ID",
    "POTION_MAX_STACK",
    "POTION_PRICE",
    "QUEST_TIER_XP",
    "SHOP_SLOTS",
    "STARTING_CHARACTER_LEVEL",
    "STARTING_CHARACTER_XP",
    "STARTING_UNLOCKED_SLOTS",
    "XP_BASE",
    "XP_STEP",
]
