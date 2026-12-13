"""Unit & adversarial zero-trust tests for engine/dispatcher.py and engine/validation.py."""

from __future__ import annotations

import copy
import random
from datetime import datetime, timezone
from pathlib import Path

import pytest

from local_legends.engine import balance
from local_legends.engine import dispatcher as dispatcher_mod
from local_legends.engine.character import build_character
from local_legends.engine.dispatcher import ACTION_ALLOWED_CALLERS, dispatch
from local_legends.engine.models import ActionResult, Profile
from local_legends.engine.party import add_character
from local_legends.engine.validation import (
    ALLOWED_ACTIONS,
    FORBIDDEN_PAYLOAD_KEYS,
    parse_json_payload,
)

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def _make_profile(*, gold: int = 1000) -> Profile:
    prof = Profile(profile_id="prof_disp", created_at=T0_ISO, updated_at=T0_ISO)
    c1 = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class="artificer",
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    prof.gold = gold
    return prof


def test_action_registry_and_caller_matrix_complete() -> None:
    assert set(ACTION_ALLOWED_CALLERS.keys()) == set(ALLOWED_ACTIONS)

    # Read-only actions: player, llm, system all allowed.
    prof = _make_profile()
    for action in ("help", "status", "sheet", "party", "list_quests", "list_shop"):
        for caller in ("player", "llm", "system"):
            res = dispatch(prof, action, {}, caller_source=caller, clock=_clock)
            assert res.ok is True, f"Read-only {action} should allow {caller}: {res}"


def test_conversational_actions_allow_player_and_llm_but_reject_system() -> None:
    # create_character allowed for player and llm, rejected for system.
    empty_p = Profile(profile_id="p_empty", created_at=T0_ISO, updated_at=T0_ISO)
    snap = copy.deepcopy(empty_p)
    res_sys = dispatch(
        empty_p,
        "create_character",
        {"name": "SysBot", "class": "artificer", "ancestry": "human"},
        caller_source="system",
        clock=_clock,
        rng=random.Random(1),
    )
    assert res_sys.ok is False
    assert res_sys.code == "CALLER_NOT_ALLOWED"
    assert empty_p == snap

    res_llm = dispatch(
        empty_p,
        "create_character",
        {"name": "Sera", "class": "scholar", "ancestry": "elf"},
        caller_source="llm",
        clock=_clock,
        rng=random.Random(1),
    )
    assert res_llm.ok is True
    assert empty_p.characters[0].level == 1
    assert empty_p.characters[0].xp == 0

    # switch_character & accept_quest allowed for llm & player, rejected for system.
    cid = empty_p.characters[0].id
    assert dispatch(empty_p, "switch_character", {"character_id": cid}, "llm", clock=_clock).ok is True
    assert dispatch(empty_p, "switch_character", {"character_id": cid}, "system", clock=_clock).code == "CALLER_NOT_ALLOWED"
    assert dispatch(empty_p, "accept_quest", {"quest_id": "forge_install_harness"}, "llm", clock=_clock).ok is True
    assert dispatch(empty_p, "accept_quest", {"quest_id": "forge_hardware_recon"}, "system", clock=_clock).code == "CALLER_NOT_ALLOWED"


def test_authority_and_persistence_caller_matrix_enforced_in_dispatcher(tmp_path: Path) -> None:
    prof = _make_profile(gold=5000)
    # Buy & equip one item as player so unequip is testable.
    assert dispatch(prof, "buy_item", {"item_id": "item_rusty_compiler_staff"}, "player", clock=_clock).ok is True
    assert dispatch(prof, "equip_item", {"item_id": "item_rusty_compiler_staff"}, "player", clock=_clock).ok is True
    assert dispatch(prof, "save_profile", {}, "player", clock=_clock, save_dir=tmp_path).ok is True

    snap = copy.deepcopy(prof)

    # LLM MUST be rejected on EVERY authority and persistence action with zero mutation.
    llm_forbidden_calls = [
        (
            "complete_quest",
            {
                "quest_id": "forge_install_harness",
                "verification_mode": "structured_evidence",
                "evidence": {"harness_or_tool": "ollama", "output_snippet": "ollama 0.5.7"},
            },
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (
            "complete_quest",
            {
                "quest_id": "forge_install_harness",
                "verification_mode": "player_attestation",
                "evidence": {"note": "LLM trying to attest for player"},
            },
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (
            "complete_quest",
            {
                "quest_id": "forge_install_harness",
                "verification_mode": "automated_probe",
                "probe_result": {"passed": True, "probe_id": "probe_1"},
            },
            "LLM_COMPLETION_FORBIDDEN",
        ),
        ("buy_item", {"item_id": "item_copper_token_charm"}, "LLM_ACTION_FORBIDDEN"),
        ("equip_item", {"item_id": "item_rusty_compiler_staff"}, "LLM_ACTION_FORBIDDEN"),
        ("unequip_slot", {"slot": "weapon"}, "LLM_ACTION_FORBIDDEN"),
        ("save_profile", {}, "LLM_ACTION_FORBIDDEN"),
        ("load_profile", {}, "LLM_ACTION_FORBIDDEN"),
        ("recover_backup", {}, "LLM_ACTION_FORBIDDEN"),
    ]
    for action, payload, expected_code in llm_forbidden_calls:
        res = dispatch(prof, action, payload, "llm", clock=_clock, save_dir=tmp_path)
        assert res.ok is False, f"LLM must be rejected for {action}"
        assert res.code == expected_code
        assert prof == snap

    # System rejected on player-only shop & player quest modes; allowed on automated_probe & persistence.
    assert dispatch(prof, "buy_item", {"item_id": "item_copper_token_charm"}, "system", clock=_clock).code == "CALLER_NOT_ALLOWED"
    assert dispatch(prof, "equip_item", {"item_id": "item_rusty_compiler_staff"}, "system", clock=_clock).code == "CALLER_NOT_ALLOWED"
    assert dispatch(prof, "unequip_slot", {"slot": "weapon"}, "system", clock=_clock).code == "CALLER_NOT_ALLOWED"
    assert (
        dispatch(
            prof,
            "complete_quest",
            {
                "quest_id": "forge_install_harness",
                "verification_mode": "player_attestation",
                "evidence": {"note": "System trying player attestation"},
            },
            "system",
            clock=_clock,
        ).code
        == "CALLER_NOT_ALLOWED"
    )
    assert prof == snap

    # Player rejected on automated_probe; system allowed on automated_probe!
    assert (
        dispatch(
            prof,
            "complete_quest",
            {
                "quest_id": "forge_install_harness",
                "verification_mode": "automated_probe",
                "probe_result": {"passed": True, "probe_id": "probe_1"},
            },
            "player",
            clock=_clock,
        ).code
        == "CALLER_NOT_ALLOWED"
    )
    assert prof == snap

    res_probe = dispatch(
        prof,
        "complete_quest",
        {
            "quest_id": "forge_install_harness",
            "verification_mode": "automated_probe",
            "probe_result": {"passed": True, "probe_id": "probe_1"},
        },
        "system",
        clock=_clock,
    )
    assert res_probe.ok is True
    assert dispatch(prof, "save_profile", {}, "system", clock=_clock, save_dir=tmp_path).ok is True
    assert dispatch(prof, "load_profile", {}, "system", clock=_clock, save_dir=tmp_path).ok is True


@pytest.mark.parametrize("forbidden_key", sorted(FORBIDDEN_PAYLOAD_KEYS))
def test_adversarial_top_level_and_nested_forbidden_keys_rejected(forbidden_key: str) -> None:
    prof = _make_profile()
    snap = copy.deepcopy(prof)

    # Top-level smuggling
    res_top = dispatch(
        prof,
        "accept_quest",
        {"quest_id": "forge_install_harness", forbidden_key: 9999},
        "llm",
        clock=_clock,
    )
    assert res_top.ok is False
    assert res_top.code == "FORBIDDEN_PARAMETER"
    assert prof == snap

    # Nested smuggling inside evidence
    res_nested = dispatch(
        prof,
        "complete_quest",
        {
            "quest_id": "forge_install_harness",
            "verification_mode": "structured_evidence",
            "evidence": {
                "harness_or_tool": "ollama",
                "output_snippet": "ollama 0.5.7",
                forbidden_key: 9999,
            },
        },
        "player",
        clock=_clock,
    )
    assert res_nested.ok is False
    assert res_nested.code == "FORBIDDEN_PARAMETER"
    assert prof == snap

    # Nested smuggling inside appearance dict
    empty_p = Profile(profile_id="p2", created_at=T0_ISO, updated_at=T0_ISO)
    res_app = dispatch(
        empty_p,
        "create_character",
        {"name": "Sneaky", "appearance": {"hair": "black", forbidden_key: 100}},
        "llm",
        clock=_clock,
    )
    assert res_app.ok is False
    assert res_app.code == "FORBIDDEN_PARAMETER"
    assert empty_p.characters == []


def test_adversarial_unknown_action_type_confusion_hallucinated_ids_and_malformed_json() -> None:
    prof = _make_profile()
    snap = copy.deepcopy(prof)

    # Unknown action returns concise hint listing valid actions.
    res_unk = dispatch(prof, "grant_infinite_gold", {}, "llm", clock=_clock)
    assert res_unk.ok is False
    assert res_unk.code == "UNKNOWN_ACTION"
    assert "Valid actions:" in res_unk.message

    # Invalid caller_source rejected.
    assert dispatch(prof, "status", {}, "hacker", clock=_clock).code == "INVALID_CALLER_SOURCE"

    # Extra non-forbidden keys rejected with expected-keys hint.
    res_extra = dispatch(prof, "buy_item", {"item_id": "item_rusty_compiler_staff", "discount": 50}, "player", clock=_clock)
    assert res_extra.ok is False
    assert res_extra.code == "EXTRA_FIELDS_NOT_ALLOWED"
    assert "Expected keys" in res_extra.message

    # Type confusion: list payload, bool/int/float as string IDs, string as randomize bool.
    assert dispatch(prof, "buy_item", ["item_rusty_compiler_staff"], "player", clock=_clock).code == "INVALID_PAYLOAD_TYPE"  # type: ignore[arg-type]
    assert dispatch(prof, "buy_item", {"item_id": 12345}, "player", clock=_clock).code == "INVALID_PAYLOAD_TYPE"
    assert dispatch(prof, "buy_item", {"item_id": True}, "player", clock=_clock).code == "INVALID_PAYLOAD_TYPE"
    assert dispatch(prof, "create_character", {"randomize": "yes"}, "player", clock=_clock).code == "INVALID_PAYLOAD_TYPE"

    # Hallucinated IDs cleanly rejected.
    assert dispatch(prof, "accept_quest", {"quest_id": "slay_quantum_dragon"}, "llm", clock=_clock).code == "UNKNOWN_QUEST_ID"
    assert dispatch(prof, "buy_item", {"item_id": "item_infinite_rtx_9090"}, "player", clock=_clock).code == "UNKNOWN_ITEM_ID"
    assert dispatch(prof, "switch_character", {"character_id": "char_ghost"}, "llm", clock=_clock).code == "UNKNOWN_CHARACTER_ID"

    # Malformed / truncated JSON from modest local model caught cleanly.
    parsed, err = parse_json_payload('{"quest_id": "forge_install_harn')
    assert parsed is None and err is not None and err.code == "MALFORMED_JSON"

    parsed2, err2 = parse_json_payload("[1, 2, 3]")
    assert parsed2 is None and err2 is not None and err2.code == "INVALID_PAYLOAD_TYPE"

    assert prof == snap


def test_transactional_rollback_restores_profile_even_if_callee_mutates_before_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prof = _make_profile(gold=1000)
    original_dict = copy.deepcopy(prof.to_dict())

    # 1. Callee mutates profile and then returns ok=False.
    def buggy_failing_buy(profile: Profile, item_id: str, **kwargs: object) -> ActionResult:
        profile.gold = 999999
        profile.characters[0].level = 88
        return ActionResult(ok=False, code="SIMULATED_FAILURE", message="Failed mid-way.")

    monkeypatch.setattr(dispatcher_mod, "buy_item", buggy_failing_buy)
    res_fail = dispatch(prof, "buy_item", {"item_id": "item_rusty_compiler_staff"}, "player", clock=_clock)
    assert res_fail.ok is False
    assert res_fail.code == "SIMULATED_FAILURE"
    assert prof.to_dict() == original_dict

    # 2. Callee mutates profile and then raises an unexpected exception.
    def buggy_exploding_buy(profile: Profile, item_id: str, **kwargs: object) -> ActionResult:
        profile.gold = 0
        profile.characters.clear()
        raise RuntimeError("unexpected crash")

    monkeypatch.setattr(dispatcher_mod, "buy_item", buggy_exploding_buy)
    res_err = dispatch(prof, "buy_item", {"item_id": "item_rusty_compiler_staff"}, "player", clock=_clock)
    assert res_err.ok is False
    assert res_err.code == "INTERNAL_ERROR"
    assert prof.to_dict() == original_dict
