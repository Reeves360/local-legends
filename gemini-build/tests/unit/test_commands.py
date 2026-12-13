"""Unit tests for Milestone 7 Task 7.2 — namespaced deterministic text command parser."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from local_legends.engine import balance
from local_legends.engine import commands as commands_mod
from local_legends.engine.commands import (
    COMMAND_SPECS,
    execute_command,
    format_help_lines,
    parse_command,
)
from local_legends.engine.models import ActionResult, Profile

T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _clock() -> datetime:
    return T0_DT


def test_help_generated_from_single_command_registry_covers_all_required_commands() -> None:
    required = {
        "help",
        "status",
        "sheet",
        "party",
        "create",
        "switch",
        "quests",
        "accept",
        "verify",
        "confirm-quest",
        "shop",
        "buy",
        "equip",
        "unequip",
        "save",
        "load",
    }
    assert required.issubset(set(COMMAND_SPECS.keys()))

    lines = format_help_lines()
    assert len(lines) == len(COMMAND_SPECS)
    for name, spec in COMMAND_SPECS.items():
        assert spec.usage.startswith(balance.COMMAND_NAMESPACE)
        assert any(spec.usage in line and spec.summary in line for line in lines), (
            f"Help output missing command '{name}'"
        )

    # Calling `/legends help` through execute_command returns the exact same lines.
    prof = Profile(profile_id="p_help", created_at=T0_ISO, updated_at=T0_ISO)
    res = execute_command(prof, "/legends help", clock=_clock)
    assert res.ok is True
    assert res.code == "HELP"
    assert tuple(res.data["commands"]) == lines


def test_parse_quoted_strings_and_structured_verify_coercion() -> None:
    parsed_create, err = parse_command(
        '/legends create --name "Lyra Star" --class artificer --ancestry half-elf '
        '--gender non-binary --hair "silver braided" --facial-hair skip'
    )
    assert err is None and parsed_create is not None
    assert parsed_create.action == "create_character"
    assert parsed_create.payload == {
        "name": "Lyra Star",
        "class": "artificer",
        "ancestry": "half-elf",
        "gender": "non-binary",
        "appearance": {"hair": "silver braided", "facial_hair": "skip"},
    }

    parsed_verify, err_v = parse_command(
        '/legends verify bench_baseline_speed model_name="qwen2.5:3b" '
        "tokens_per_sec=34.5 context_length=4096"
    )
    assert err_v is None and parsed_verify is not None
    assert parsed_verify.action == "complete_quest"
    assert parsed_verify.payload == {
        "quest_id": "bench_baseline_speed",
        "verification_mode": "structured_evidence",
        "evidence": {
            "model_name": "qwen2.5:3b",
            "tokens_per_sec": 34.5,
            "context_length": 4096,
        },
    }

    parsed_confirm, err_c = parse_command(
        '/legends confirm-quest forge_install_harness --note "Ollama 0.5.7 already installed" '
        '--env "Windows 11 CPU"'
    )
    assert err_c is None and parsed_confirm is not None
    assert parsed_confirm.payload == {
        "quest_id": "forge_install_harness",
        "verification_mode": "player_attestation",
        "evidence": {
            "note": "Ollama 0.5.7 already installed",
            "environment": "Windows 11 CPU",
        },
    }


def test_parser_rejects_unnamespaced_unbalanced_quotes_control_chars_and_oversized() -> None:
    # Unnamespaced bare commands rejected.
    for bare in ("/status", "/buy item_rusty_compiler_staff", "status"):
        parsed, err = parse_command(bare)
        assert parsed is None and err is not None and err.code == "INVALID_NAMESPACE"

    # Unbalanced quotes rejected cleanly.
    parsed_q, err_q = parse_command('/legends create --name "Lyra Star')
    assert parsed_q is None and err_q is not None and err_q.code == "UNBALANCED_QUOTES"

    # Control characters rejected cleanly.
    parsed_c, err_c = parse_command("/legends status\n/legends buy item_1")
    assert parsed_c is None and err_c is not None and err_c.code == "INVALID_CHARACTERS"

    # Oversized command rejected cleanly.
    huge = "/legends confirm-quest q1 --note " + ("a" * (balance.MAX_COMMAND_LENGTH + 10))
    parsed_big, err_big = parse_command(huge)
    assert parsed_big is None and err_big is not None and err_big.code == "COMMAND_TOO_LONG"


@pytest.mark.parametrize(
    ("typo", "expected_suggestion"),
    [
        ("/legends stauts", "status"),
        ("/legends qests", "quests"),
        ("/legends biu", "buy"),
        ("/legends shpo", "shop"),
    ],
)
def test_unknown_or_mistyped_subcommand_suggests_closest_match(
    typo: str, expected_suggestion: str
) -> None:
    parsed, err = parse_command(typo)
    assert parsed is None and err is not None
    assert err.code == "UNKNOWN_COMMAND"
    assert err.data["suggestion"] == expected_suggestion
    assert expected_suggestion in err.message


def test_execute_command_always_routes_through_dispatch_as_player(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[str, dict, str]] = []
    real_dispatch = commands_mod.dispatch

    def spy_dispatch(profile, action, payload, caller_source, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((action, dict(payload), caller_source))
        return real_dispatch(profile, action, payload, caller_source, **kwargs)

    monkeypatch.setattr(commands_mod, "dispatch", spy_dispatch)

    prof = Profile(profile_id="p_spy", created_at=T0_ISO, updated_at=T0_ISO)
    res = execute_command(
        prof,
        '/legends create --name "Lyra" --class artificer --ancestry elf',
        clock=_clock,
        save_dir=tmp_path,
    )
    assert res.ok is True
    assert len(calls) == 1
    assert calls[0][0] == "create_character"
    assert calls[0][2] == "player"
