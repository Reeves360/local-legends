"""Unit tests for the provisional HostAdapter contract and generated LLM tool surface."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from local_legends.engine.dispatcher import ACTION_ALLOWED_CALLERS
from local_legends.engine.validation import ACTION_SCHEMAS, FORBIDDEN_PAYLOAD_KEYS
from local_legends.hermes_adapter.contract import (
    EventOrigin,
    HostAdapter,
    ToolSpec,
    map_origin_to_caller_source,
)
from local_legends.hermes_adapter.tools import (
    LLM_TOOL_BY_NAME,
    LLM_TOOL_SPECS,
    TOOL_NAME_PREFIX,
    build_llm_tool_specs,
    resolve_tool_action,
)
from tests.adapter.fake_hermes_host import FakeHermesHost

EXPECTED_EXPOSED_ACTIONS: frozenset[str] = frozenset(
    {
        "help",
        "status",
        "sheet",
        "party",
        "list_quests",
        "list_shop",
        "create_character",
        "switch_character",
        "accept_quest",
    }
)

FORBIDDEN_EXPOSED_ACTIONS: frozenset[str] = frozenset(
    {
        "complete_quest",
        "buy_item",
        "equip_item",
        "unequip_slot",
        "save_profile",
        "load_profile",
        "recover_backup",
    }
)


def _collect_all_schema_property_names(schema: Any) -> set[str]:
    """Recursively collect every declared property name in a JSON Schema dict."""
    found: set[str] = set()
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict):
            for key, subschema in props.items():
                found.add(key)
                found.update(_collect_all_schema_property_names(subschema))
        for key, value in schema.items():
            if key != "properties":
                found.update(_collect_all_schema_property_names(value))
    elif isinstance(schema, (list, tuple)):
        for item in schema:
            found.update(_collect_all_schema_property_names(item))
    return found


def _assert_additional_properties_false_everywhere(schema: Any, path: str = "$") -> None:
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            assert schema.get("additionalProperties") is False, (
                f"Schema object at {path} must enforce additionalProperties: false"
            )
        for key, value in schema.items():
            _assert_additional_properties_false_everywhere(value, f"{path}.{key}")
    elif isinstance(schema, (list, tuple)):
        for idx, item in enumerate(schema):
            _assert_additional_properties_false_everywhere(item, f"{path}[{idx}]")


def test_fake_hermes_host_satisfies_host_adapter_protocol(tmp_path: Path) -> None:
    host = FakeHermesHost(persistent_data_dir=tmp_path)
    assert isinstance(host, HostAdapter)


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        (EventOrigin.DIRECT_PLAYER, "player"),
        (EventOrigin.SYSTEM_INTERNAL, "system"),
        (EventOrigin.LLM_TOOL_CALL, "llm"),
        (EventOrigin.UNKNOWN, "llm"),
        (None, "llm"),
        ("player", "llm"),
        ("direct_player", "llm"),
        ("system", "llm"),
        (123, "llm"),
        (object(), "llm"),
    ],
)
def test_origin_mapping_is_strictly_default_deny(origin: Any, expected: str) -> None:
    assert map_origin_to_caller_source(origin) == expected


def test_llm_tool_surface_matches_dispatcher_allowlist_exactly() -> None:
    specs = build_llm_tool_specs()
    assert specs == LLM_TOOL_SPECS

    exposed_actions = {spec.action for spec in specs}
    assert exposed_actions == EXPECTED_EXPOSED_ACTIONS

    # Cross-check against Milestone 7's dispatcher allowlist directly so it can never drift.
    dispatcher_llm_actions = {
        action for action, callers in ACTION_ALLOWED_CALLERS.items() if "llm" in callers
    }
    assert exposed_actions == dispatcher_llm_actions


def test_authority_and_persistence_actions_are_never_exposed_as_llm_tools() -> None:
    exposed_actions = {spec.action for spec in LLM_TOOL_SPECS}
    exposed_names = {spec.name for spec in LLM_TOOL_SPECS}

    for action in FORBIDDEN_EXPOSED_ACTIONS:
        assert action not in exposed_actions
        assert f"{TOOL_NAME_PREFIX}{action}" not in exposed_names
        assert resolve_tool_action(action) is None
        assert resolve_tool_action(f"{TOOL_NAME_PREFIX}{action}") is None


def test_every_tool_schema_matches_dispatcher_keys_and_disallows_extra_properties() -> None:
    for spec in LLM_TOOL_SPECS:
        assert isinstance(spec, ToolSpec)
        assert spec.name == f"{TOOL_NAME_PREFIX}{spec.action}"
        assert spec.name in LLM_TOOL_BY_NAME
        assert resolve_tool_action(spec.name) == spec.action
        assert spec.description.strip()

        required_keys, optional_keys = ACTION_SCHEMAS[spec.action]
        schema = spec.parameters_schema

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(required_keys)
        assert set(schema["properties"].keys()) == set(required_keys | optional_keys)

        _assert_additional_properties_false_everywhere(schema, path=spec.name)


def test_no_generated_tool_schema_contains_any_forbidden_field() -> None:
    extra_forbidden = {"xp", "gold", "level", "price", "caller_source", "bypass_verification"}
    all_forbidden = set(FORBIDDEN_PAYLOAD_KEYS) | extra_forbidden

    for spec in LLM_TOOL_SPECS:
        declared_props = _collect_all_schema_property_names(spec.parameters_schema)
        overlap = declared_props & all_forbidden
        assert not overlap, (
            f"Tool '{spec.name}' schema contains forbidden field(s): {sorted(overlap)}"
        )


def test_optional_filter_tool_schemas_explicitly_document_omit_behavior() -> None:
    """Regression test (Phase D / Gemma 4): optional filter fields must state they can be omitted."""
    checks = [
        ("local_legends_list_shop", "slot"),
        ("local_legends_list_quests", "track"),
        ("local_legends_sheet", "character_id"),
    ]
    for tool_name, opt_prop in checks:
        spec = LLM_TOOL_BY_NAME[tool_name]
        assert opt_prop not in spec.parameters_schema["required"]
        assert "{}" in spec.description
        prop_desc = spec.parameters_schema["properties"][opt_prop].get("description", "")
        assert "optional" in prop_desc.lower()
        assert "omit" in prop_desc.lower()
