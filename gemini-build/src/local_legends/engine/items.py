"""Static V1 Quartermaster item catalog for Local Legends.

Contains 24 unique thematic items (6 per slot across `weapon`, `trinket`,
`cloak`, and `title`; 1 item per rarity tier per slot from `common` at 300g
up to aspirational `mythic` relics at 18,000g).

All item prices and XP bonus percentages are derived exclusively from
`local_legends.engine.balance` so playtest retuning never requires touching
game logic. All V1 items are unique (`unique=True`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from local_legends.engine import balance


@dataclass(frozen=True, slots=True)
class ItemDefinition:
    """Immutable definition of a Quartermaster gear or title item."""

    id: str
    name: str
    description: str
    slot: str
    rarity: str
    required_quests: tuple[str, ...] = ()
    min_profile_level: int = 1
    unique: bool = True
    consumable: bool = False
    custom_price: int | None = None

    @property
    def price(self) -> int:
        """Resolve gold price strictly from `balance.py`."""
        if self.custom_price is not None:
            return self.custom_price
        return balance.ITEM_RARITY_PRICES[self.rarity]

    @property
    def xp_bonus_pct(self) -> int:
        """Resolve XP bonus percentage strictly from `balance.ITEM_RARITY_XP_BONUS_PCT`."""
        if self.consumable:
            return 0
        return balance.ITEM_RARITY_XP_BONUS_PCT[self.rarity]


ITEM_CATALOG: tuple[ItemDefinition, ...] = (
    # --- Weapons (6) ---
    ItemDefinition(
        id="item_rusty_compiler_staff",
        name="Rusty Compiler Staff",
        description="A weathered ironwood staff etched with starter terminal glyphs.",
        slot="weapon",
        rarity="common",
    ),
    ItemDefinition(
        id="item_quantized_shortblade",
        name="Quantized Shortblade",
        description="A compact 4-bit-forged blade balanced for swift local inference.",
        slot="weapon",
        rarity="uncommon",
        required_quests=("models_choose_first_model",),
    ),
    ItemDefinition(
        id="item_tensor_forged_halberd",
        name="Tensor-Forged Halberd",
        description="Heavy twin-edged polearm calibrated by real token-per-second trials.",
        slot="weapon",
        rarity="rare",
        required_quests=("bench_baseline_speed",),
        min_profile_level=10,
    ),
    ItemDefinition(
        id="item_dual_forge_greathammer",
        name="Dual-Forge Greathammer",
        description="Tempered across two distinct local runtimes for balanced speed and control.",
        slot="weapon",
        rarity="epic",
        required_quests=("forge_second_harness_compare",),
        min_profile_level=20,
    ),
    ItemDefinition(
        id="item_archmage_context_scepter",
        name="Archmage's Context Scepter",
        description="Crystalline scepter humming with long-context mastery and tuned throughput.",
        slot="weapon",
        rarity="legendary",
        required_quests=("bench_full_setup_scorecard",),
        min_profile_level=30,
    ),
    ItemDefinition(
        id="item_sovereign_weights_glaive",
        name="Sovereign Weights Glaive",
        description="Mythic polearm forged for masters commanding an entire local model roster.",
        slot="weapon",
        rarity="mythic",
        required_quests=("models_task_routing_matrix", "bench_full_setup_scorecard"),
        min_profile_level=50,
    ),
    # --- Trinkets (6) ---
    ItemDefinition(
        id="item_copper_token_charm",
        name="Copper Token Charm",
        description="A lucky pocket token stamped with the seal of the Local Forge.",
        slot="trinket",
        rarity="common",
    ),
    ItemDefinition(
        id="item_whispering_tuning_fork",
        name="Whispering Tuning Fork",
        description="Resonates cleanly with offline audio pipelines and clear speech.",
        slot="trinket",
        rarity="uncommon",
        required_quests=("voice_audio_stack_survey",),
    ),
    ItemDefinition(
        id="item_obsidian_kv_prism",
        name="Obsidian KV Prism",
        description="Refracts memory footprints so every gigabyte of RAM or VRAM counts.",
        slot="trinket",
        rarity="rare",
        required_quests=("bench_memory_footprint",),
        min_profile_level=12,
    ),
    ItemDefinition(
        id="item_echo_crystal_resonator",
        name="Echo Crystal Resonator",
        description="A masterwork acoustic relic forged from a full local voice loop.",
        slot="trinket",
        rarity="epic",
        required_quests=("voice_full_local_loop",),
        min_profile_level=20,
    ),
    ItemDefinition(
        id="item_vector_compass_astrolabe",
        name="Vector Compass Astrolabe",
        description="Aligns local embeddings and retrieval passages with unerring precision.",
        slot="trinket",
        rarity="legendary",
        required_quests=("models_embedding_scout", "plugins_local_rag_index"),
        min_profile_level=30,
    ),
    ItemDefinition(
        id="item_eternal_context_chronometer",
        name="Eternal Context Chronometer",
        description="Mythic timepiece measuring compressed KV caches and personal eval suites.",
        slot="trinket",
        rarity="mythic",
        required_quests=("bench_kv_cache_quantization", "bench_personal_eval_suite"),
        min_profile_level=50,
    ),
    # --- Cloaks (6) ---
    ItemDefinition(
        id="item_apprentice_terminal_shawl",
        name="Apprentice Terminal Shawl",
        description="Warm slate-woven cloak worn by newcomers exploring their machine.",
        slot="cloak",
        rarity="common",
    ),
    ItemDefinition(
        id="item_loopback_traveler_cape",
        name="Loopback Traveler's Cape",
        description="Stitched with 127.0.0.1 wards for adventurers who thrive offline.",
        slot="cloak",
        rarity="uncommon",
        required_quests=("forge_offline_airplane_trial",),
    ),
    ItemDefinition(
        id="item_shroud_of_the_sandbox",
        name="Shroud of the Sandbox",
        description="A disciplined dark mantle symbolizing least-privilege tool boundaries.",
        slot="cloak",
        rarity="rare",
        required_quests=("plugins_safe_permission_audit",),
        min_profile_level=15,
    ),
    ItemDefinition(
        id="item_mantle_of_local_sovereignty",
        name="Mantle of Local Sovereignty",
        description="Embroidered with retrieval runes from a private local knowledge vault.",
        slot="cloak",
        rarity="epic",
        required_quests=("plugins_local_rag_index",),
        min_profile_level=25,
    ),
    ItemDefinition(
        id="item_vestment_of_chained_tools",
        name="Vestment of Chained Tools",
        description="Woven with deterministic safeguards against malformed tool outputs.",
        slot="cloak",
        rarity="legendary",
        required_quests=("plugins_schema_error_recovery", "plugins_multi_step_workflow"),
        min_profile_level=35,
    ),
    ItemDefinition(
        id="item_aegis_of_the_offline_citadel",
        name="Aegis of the Offline Citadel",
        description="Mythic cloak signifying total air-gapped mastery across text, code, and voice.",
        slot="cloak",
        rarity="mythic",
        required_quests=("forge_reproducible_preset", "voice_full_local_loop"),
        min_profile_level=50,
    ),
    # --- Titles (6) ---
    ItemDefinition(
        id="title_first_spark",
        name="Title: First Spark",
        description="Honorific granted to those who awakened their first local model.",
        slot="title",
        rarity="common",
        required_quests=("forge_first_local_inference",),
    ),
    ItemDefinition(
        id="title_quant_whisperer",
        name="Title: Quant Whisperer",
        description="Recognizes adventurers who weigh quantization trade-offs with precision.",
        slot="title",
        rarity="uncommon",
        required_quests=("models_compare_quants",),
    ),
    ItemDefinition(
        id="title_dungeon_benchmarker",
        name="Title: Dungeon Benchmarker",
        description="Earned by measuring latency, prompt eval, and real throughput.",
        slot="title",
        rarity="rare",
        required_quests=("bench_ttft_prompt_eval",),
        min_profile_level=15,
    ),
    ItemDefinition(
        id="title_voice_weaver",
        name="Title: Voice Weaver",
        description="Bestowed upon builders who taught their local dungeon to listen and speak.",
        slot="title",
        rarity="epic",
        required_quests=("voice_stt_to_llm_chain", "voice_llm_to_tts_narrator"),
        min_profile_level=25,
    ),
    ItemDefinition(
        id="title_local_legend",
        name="Title: Local Legend",
        description="Legendary title for masters of reproducible local-LLM dungeons.",
        slot="title",
        rarity="legendary",
        required_quests=("forge_reproducible_preset",),
        min_profile_level=40,
    ),
    ItemDefinition(
        id="title_grand_archivist_of_silicon",
        name="Title: Grand Archivist of Silicon",
        description="Mythic honorific reserved for the highest stewards of local compute.",
        slot="title",
        rarity="mythic",
        required_quests=("models_task_routing_matrix", "plugins_connect_local_editor"),
        min_profile_level=60,
    ),
    # --- Consumables (1) ---
    ItemDefinition(
        id=balance.POTION_ITEM_ID,
        name="Recovery Potion",
        description=(
            f"Restores +{balance.POTION_HEAL_PCT}% max HP to one party member "
            "(can revive a fainted adventurer). Stackable consumable."
        ),
        slot=balance.CONSUMABLE_SLOT,
        rarity="common",
        unique=False,
        consumable=True,
        custom_price=balance.POTION_PRICE,
    ),
)

ITEM_REGISTRY: Mapping[str, ItemDefinition] = MappingProxyType(
    {item.id: item for item in ITEM_CATALOG}
)


def get_item(item_id: str) -> ItemDefinition | None:
    """Look up an item definition by immutable slug ID."""
    return ITEM_REGISTRY.get(item_id)


__all__ = [
    "ITEM_CATALOG",
    "ITEM_REGISTRY",
    "ItemDefinition",
    "get_item",
]
