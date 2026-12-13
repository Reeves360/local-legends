"""Generated LLM tool surface derived directly from Milestone 7's dispatcher registry.

Security & Drift-Prevention Guarantees:
- Generated directly from `engine.dispatcher.ACTION_ALLOWED_CALLERS` and
  `engine.validation.ACTION_SCHEMAS` so tool schemas can NEVER drift from the
  dispatcher.
- Exposes ONLY actions where `"llm"` is explicitly authorized (read-only and
  conversational actions). Authority actions (`complete_quest`, `buy_item`,
  `equip_item`, `unequip_slot`) and persistence actions (`save_profile`,
  `load_profile`, `recover_backup`) are NEVER exposed as LLM tools.
- Every generated JSON Schema sets `"additionalProperties": False` (including
  nested `appearance`) and contains zero forbidden state fields (`xp`, `gold`,
  `level`, `price`, `caller_source`, etc.).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

from local_legends.engine import balance
from local_legends.engine.dispatcher import ACTION_ALLOWED_CALLERS
from local_legends.engine.validation import ACTION_SCHEMAS
from local_legends.hermes_adapter.contract import ToolSpec

TOOL_NAME_PREFIX: Final[str] = "local_legends_"

_ACTION_DESCRIPTIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "help": "List all valid Local Legends /legends commands and one-line usage.",
        "status": "Get active character, XP progress, gold balance, and Profile Level.",
        "sheet": (
            "Inspect full character sheet, appearance, and equipped gear. "
            "Call with {} for the active character, or pass optional 'character_id'."
        ),
        "party": "Get party roster, member levels, Profile Level, and unlocked slots.",
        "list_quests": (
            "List available local-LLM quests and repeatable lab bounties. "
            "Call with {} for all tracks, or pass optional 'track'."
        ),
        "list_shop": (
            "Browse Quartermaster shop items, prices, and ownership flags. "
            "Call with {} to list all items, or pass optional 'slot'."
        ),
        "create_character": (
            "Create a new Level 1 adventurer (supports explicit values, skip, or randomize)."
        ),
        "switch_character": "Switch which party member is active and earns XP.",
        "accept_quest": "Accept an eligible quest into the player's active quest log.",
    }
)


def _property_schema(action: str, key: str) -> dict[str, Any]:
    if key == "character_id":
        schema: dict[str, Any] = {
            "type": "string",
            "minLength": 1,
            "maxLength": balance.MAX_ID_LENGTH,
        }
        if action == "sheet":
            schema["description"] = "Optional character ID; omit to inspect the active character."
        return schema
    if key == "quest_id":
        return {"type": "string", "minLength": 1, "maxLength": balance.MAX_ID_LENGTH}
    if key == "track":
        return {
            "type": "string",
            "enum": list(balance.ALLOWED_QUEST_TRACKS),
            "description": "Optional track filter; omit to list quests across all tracks.",
        }
    if key == "slot":
        return {
            "type": "string",
            "enum": list(balance.EQUIPMENT_SLOTS),
            "description": "Optional slot filter; omit to list all Quartermaster shop items.",
        }
    if key == "name":
        return {
            "type": "string",
            "minLength": balance.MIN_NAME_LENGTH,
            "maxLength": balance.MAX_NAME_LENGTH,
        }
    if key == "class":
        return {
            "type": "string",
            "enum": [*balance.ALLOWED_CLASSES, "skip", "randomize"],
        }
    if key == "ancestry":
        return {
            "type": "string",
            "enum": [*balance.ALLOWED_ANCESTRIES, "skip", "randomize"],
        }
    if key == "gender":
        return {"type": ["string", "null"], "maxLength": balance.MAX_GENDER_LENGTH}
    if key == "randomize":
        return {"type": "boolean"}
    if key == "appearance":
        return {
            "oneOf": [
                {"type": "null"},
                {"type": "string", "enum": ["skip", "randomize"]},
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        field: {
                            "type": ["string", "null"],
                            "maxLength": balance.APPEARANCE_MAX_LENGTHS[field],
                        }
                        for field in balance.APPEARANCE_FIELDS
                    },
                },
            ]
        }
    raise KeyError(f"Unhandled schema property '{key}' for LLM tool action '{action}'.")


def _build_parameters_schema(action: str) -> dict[str, Any]:
    required_keys, optional_keys = ACTION_SCHEMAS[action]
    all_keys = sorted(required_keys | optional_keys)
    properties = {key: _property_schema(action, key) for key in all_keys}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": sorted(required_keys),
    }


def build_llm_tool_specs() -> tuple[ToolSpec, ...]:
    """Generate the exact tuple of LLM-exposed tools from the dispatcher registry."""
    specs: list[ToolSpec] = []
    for action, allowed_callers in ACTION_ALLOWED_CALLERS.items():
        if "llm" not in allowed_callers:
            continue
        specs.append(
            ToolSpec(
                name=f"{TOOL_NAME_PREFIX}{action}",
                action=action,
                description=_ACTION_DESCRIPTIONS[action],
                parameters_schema=_build_parameters_schema(action),
            )
        )
    return tuple(specs)


LLM_TOOL_SPECS: Final[tuple[ToolSpec, ...]] = build_llm_tool_specs()
LLM_TOOL_BY_NAME: Final[Mapping[str, ToolSpec]] = MappingProxyType(
    {spec.name: spec for spec in LLM_TOOL_SPECS}
)


def resolve_tool_action(tool_name: str) -> str | None:
    """Resolve an exposed LLM tool name to its dispatcher action, or None if unexposed."""
    spec = LLM_TOOL_BY_NAME.get(tool_name)
    return spec.action if spec is not None else None


__all__ = [
    "LLM_TOOL_BY_NAME",
    "LLM_TOOL_SPECS",
    "TOOL_NAME_PREFIX",
    "build_llm_tool_specs",
    "resolve_tool_action",
]
