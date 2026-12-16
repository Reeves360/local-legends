"""Deterministic namespaced MUD text command parser for Local Legends.

All commands live under `balance.COMMAND_NAMESPACE` (`/legends`) until Hermes
command routing (`H-03`) is verified.

Key guarantees:
- `/legends help` output is generated directly from `COMMAND_SPECS` — the same
  single registry the parser uses (zero hand-maintained duplicate help lists).
- `execute_command` ALWAYS invokes `engine.dispatcher.dispatch(..., caller_source="player")`
  and never bypasses the dispatcher.
- Supports quoted strings (via `shlex`), rejects unbalanced quotes, control
  characters, and oversized input with helpful usage errors, and suggests the
  closest matching subcommand on typos.
"""

from __future__ import annotations

import difflib
import random
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from local_legends.engine import balance
from local_legends.engine.dispatcher import dispatch
from local_legends.engine.models import ActionResult, Profile

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """Single source of truth describing a namespaced `/legends` subcommand."""

    name: str
    action: str
    usage: str
    summary: str


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    """Validated parser output ready for `dispatch(..., caller_source='player')`."""

    subcommand: str
    action: str
    payload: Mapping[str, Any]


COMMAND_SPECS: Mapping[str, CommandSpec] = MappingProxyType(
    {
        "help": CommandSpec(
            name="help",
            action="help",
            usage=f"{balance.COMMAND_NAMESPACE} help",
            summary="List all Local Legends commands and usage.",
        ),
        "status": CommandSpec(
            name="status",
            action="status",
            usage=f"{balance.COMMAND_NAMESPACE} status",
            summary="Show active character, XP progress, gold, and Profile Level.",
        ),
        "sheet": CommandSpec(
            name="sheet",
            action="sheet",
            usage=f"{balance.COMMAND_NAMESPACE} sheet [character_id]",
            summary="Inspect character sheet, appearance, and equipped gear.",
        ),
        "party": CommandSpec(
            name="party",
            action="party",
            usage=f"{balance.COMMAND_NAMESPACE} party",
            summary="Show party roster, levels, and unlocked slots.",
        ),
        "create": CommandSpec(
            name="create",
            action="create_character",
            usage=(
                f"{balance.COMMAND_NAMESPACE} create [--name NAME] [--class CLASS] "
                "[--ancestry ANCESTRY] [--gender GENDER] [--height H] [--build B] "
                "[--skin S] [--hair H] [--eyes E] [--makeup M] [--facial-hair F] [--randomize]"
            ),
            summary="Create a new Level 1 adventurer (supports skip/randomize).",
        ),
        "switch": CommandSpec(
            name="switch",
            action="switch_character",
            usage=f"{balance.COMMAND_NAMESPACE} switch <character_id>",
            summary="Switch which party member is active and earns XP.",
        ),
        "quests": CommandSpec(
            name="quests",
            action="list_quests",
            usage=f"{balance.COMMAND_NAMESPACE} quests [track]",
            summary="List eligible quests and repeatable lab bounties.",
        ),
        "accept": CommandSpec(
            name="accept",
            action="accept_quest",
            usage=f"{balance.COMMAND_NAMESPACE} accept <quest_id>",
            summary="Accept an available quest into your active quest log.",
        ),
        "verify": CommandSpec(
            name="verify",
            action="complete_quest",
            usage=f"{balance.COMMAND_NAMESPACE} verify <quest_id> [--target KEY] key=value ...",
            summary="Submit structured evidence to verify and complete a quest or bounty.",
        ),
        "confirm-quest": CommandSpec(
            name="confirm-quest",
            action="complete_quest",
            usage=(
                f'{balance.COMMAND_NAMESPACE} confirm-quest <quest_id> '
                '--note "TEXT" [--env "TEXT"] [--target KEY]'
            ),
            summary="Complete a quest via explicit player attestation.",
        ),
        "shop": CommandSpec(
            name="shop",
            action="list_shop",
            usage=f"{balance.COMMAND_NAMESPACE} shop [slot]",
            summary="Browse Quartermaster shop items and affordability.",
        ),
        "buy": CommandSpec(
            name="buy",
            action="buy_item",
            usage=f"{balance.COMMAND_NAMESPACE} buy <item_id>",
            summary="Buy a unique item from the Quartermaster shop.",
        ),
        "equip": CommandSpec(
            name="equip",
            action="equip_item",
            usage=f"{balance.COMMAND_NAMESPACE} equip <item_id> [--character ID]",
            summary="Equip an owned item onto the active (or specified) character.",
        ),
        "unequip": CommandSpec(
            name="unequip",
            action="unequip_slot",
            usage=f"{balance.COMMAND_NAMESPACE} unequip <slot> [--character ID]",
            summary="Unequip an item from a gear slot.",
        ),
        "heal": CommandSpec(
            name="heal",
            action="use_potion",
            usage=f"{balance.COMMAND_NAMESPACE} heal [character_id]",
            summary=f"Drink a Recovery Potion (+{balance.POTION_HEAL_PCT}% max HP) on a party member.",
        ),
        "save": CommandSpec(
            name="save",
            action="save_profile",
            usage=f"{balance.COMMAND_NAMESPACE} save [dir]",
            summary="Atomically save your profile to external storage.",
        ),
        "load": CommandSpec(
            name="load",
            action="load_profile",
            usage=f"{balance.COMMAND_NAMESPACE} load [dir]",
            summary="Load your profile from external storage.",
        ),
        "recover": CommandSpec(
            name="recover",
            action="recover_backup",
            usage=f"{balance.COMMAND_NAMESPACE} recover [dir]",
            summary="Explicitly restore profile.json from profile.json.bak.",
        ),
    }
)

_FLOAT_EVIDENCE_FIELDS: frozenset[str] = frozenset(
    {
        "ram_gb",
        "vram_gb",
        "size_gb",
        "tokens_per_sec",
        "prompt_eval_tps",
        "ttft_ms",
        "latency_ms",
        "memory_gb",
        "metric_a",
        "metric_b",
    }
)
_INT_EVIDENCE_FIELDS: frozenset[str] = frozenset({"context_length"})

_CREATE_FLAGS: Mapping[str, tuple[str, str]] = {
    "--name": ("top", "name"),
    "--class": ("top", "class"),
    "--gender": ("top", "gender"),
    "--ancestry": ("top", "ancestry"),
    "--height": ("appearance", "height"),
    "--build": ("appearance", "build"),
    "--skin": ("appearance", "skin"),
    "--hair": ("appearance", "hair"),
    "--eyes": ("appearance", "eyes"),
    "--makeup": ("appearance", "makeup"),
    "--facial-hair": ("appearance", "facial_hair"),
}


def format_help_lines() -> tuple[str, ...]:
    """Generate one-line command help entries strictly from `COMMAND_SPECS`."""
    return tuple(f"{spec.usage} — {spec.summary}" for spec in COMMAND_SPECS.values())


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _usage_error(code: str, message: str, *, spec: CommandSpec | None = None) -> ActionResult:
    full_msg = f"{message} Usage: {spec.usage}" if spec is not None else message
    data = {"usage": spec.usage} if spec is not None else {}
    return ActionResult(ok=False, code=code, message=full_msg, data=data)


def _coerce_evidence_value(key: str, raw_val: str) -> tuple[Any, str | None]:
    if key in _INT_EVIDENCE_FIELDS:
        try:
            return int(raw_val), None
        except ValueError:
            return None, f"Evidence field '{key}' expects an integer (got {raw_val!r})."
    if key in _FLOAT_EVIDENCE_FIELDS:
        try:
            return float(raw_val), None
        except ValueError:
            return None, f"Evidence field '{key}' expects a number (got {raw_val!r})."
    return raw_val, None


def _parse_create_args(args: list[str], spec: CommandSpec) -> tuple[dict[str, Any] | None, ActionResult | None]:
    payload: dict[str, Any] = {}
    appearance: dict[str, str] = {}
    idx = 0
    while idx < len(args):
        token = args[idx]
        if token == "--randomize":
            payload["randomize"] = True
            idx += 1
            continue
        if token in _CREATE_FLAGS:
            if idx + 1 >= len(args):
                return None, _usage_error("MISSING_FLAG_VALUE", f"Flag '{token}' requires a value.", spec=spec)
            scope, field_name = _CREATE_FLAGS[token]
            val = args[idx + 1]
            if scope == "top":
                payload[field_name] = val
            else:
                appearance[field_name] = val
            idx += 2
            continue
        return None, _usage_error(
            "INVALID_ARGUMENT",
            f"Unknown argument {token!r} for create.",
            spec=spec,
        )
    if appearance:
        payload["appearance"] = appearance
    return payload, None


def _parse_verify_args(args: list[str], spec: CommandSpec) -> tuple[dict[str, Any] | None, ActionResult | None]:
    if not args:
        return None, _usage_error("MISSING_ARGUMENT", "Missing required <quest_id>.", spec=spec)
    quest_id = args[0]
    evidence: dict[str, Any] = {}
    target_key: str | None = None

    idx = 1
    while idx < len(args):
        token = args[idx]
        if token == "--target":
            if idx + 1 >= len(args):
                return None, _usage_error("MISSING_FLAG_VALUE", "Flag '--target' requires a value.", spec=spec)
            target_key = args[idx + 1]
            idx += 2
            continue
        if "=" in token:
            key, raw_val = token.split("=", 1)
            key = key.strip()
            if not key:
                return None, _usage_error("INVALID_ARGUMENT", f"Empty key in {token!r}.", spec=spec)
            coerced, err = _coerce_evidence_value(key, raw_val)
            if err is not None:
                return None, _usage_error("INVALID_ARGUMENT", err, spec=spec)
            evidence[key] = coerced
            idx += 1
            continue
        return None, _usage_error(
            "INVALID_ARGUMENT",
            f"Expected key=value evidence pair or --target, got {token!r}.",
            spec=spec,
        )

    if not evidence:
        return None, _usage_error(
            "MISSING_ARGUMENT",
            "Provide at least one key=value evidence field.",
            spec=spec,
        )

    payload: dict[str, Any] = {
        "quest_id": quest_id,
        "verification_mode": "structured_evidence",
        "evidence": evidence,
    }
    if target_key is not None:
        payload["target_key"] = target_key
    return payload, None


def _parse_confirm_quest_args(
    args: list[str], spec: CommandSpec
) -> tuple[dict[str, Any] | None, ActionResult | None]:
    if not args:
        return None, _usage_error("MISSING_ARGUMENT", "Missing required <quest_id>.", spec=spec)
    quest_id = args[0]
    note: str | None = None
    env_text: str | None = None
    target_key: str | None = None

    idx = 1
    while idx < len(args):
        token = args[idx]
        if token in ("--note", "--env", "--target"):
            if idx + 1 >= len(args):
                return None, _usage_error("MISSING_FLAG_VALUE", f"Flag '{token}' requires a value.", spec=spec)
            val = args[idx + 1]
            if token == "--note":
                note = val
            elif token == "--env":
                env_text = val
            else:
                target_key = val
            idx += 2
            continue
        return None, _usage_error(
            "INVALID_ARGUMENT",
            f"Unknown argument {token!r} for confirm-quest.",
            spec=spec,
        )

    if note is None:
        return None, _usage_error(
            "MISSING_ARGUMENT",
            'Flag --note "TEXT" is required for confirm-quest.',
            spec=spec,
        )

    evidence: dict[str, Any] = {"note": note}
    if env_text is not None:
        evidence["environment"] = env_text

    payload: dict[str, Any] = {
        "quest_id": quest_id,
        "verification_mode": "player_attestation",
        "evidence": evidence,
    }
    if target_key is not None:
        payload["target_key"] = target_key
    return payload, None


def _parse_equip_or_unequip_args(
    args: list[str],
    *,
    first_key: str,
    spec: CommandSpec,
) -> tuple[dict[str, Any] | None, ActionResult | None]:
    if not args:
        return None, _usage_error("MISSING_ARGUMENT", f"Missing required <{first_key}>.", spec=spec)
    payload: dict[str, Any] = {first_key: args[0]}
    idx = 1
    while idx < len(args):
        token = args[idx]
        if token == "--character":
            if idx + 1 >= len(args):
                return None, _usage_error("MISSING_FLAG_VALUE", "Flag '--character' requires an ID.", spec=spec)
            payload["character_id"] = args[idx + 1]
            idx += 2
            continue
        return None, _usage_error("INVALID_ARGUMENT", f"Unexpected argument {token!r}.", spec=spec)
    return payload, None


def parse_command(raw_command: str) -> tuple[ParsedCommand | None, ActionResult | None]:
    """Parse a namespaced `/legends ...` text command into a `ParsedCommand`."""
    if not isinstance(raw_command, str):
        return None, _usage_error("INVALID_COMMAND", "Command must be a string.")
    if _has_control_chars(raw_command):
        return None, _usage_error(
            "INVALID_CHARACTERS",
            "Command must not contain control characters.",
        )
    if len(raw_command) > balance.MAX_COMMAND_LENGTH:
        return None, _usage_error(
            "COMMAND_TOO_LONG",
            f"Command exceeds maximum length of {balance.MAX_COMMAND_LENGTH} characters.",
        )
    stripped = raw_command.strip()
    if not stripped:
        return None, _usage_error(
            "EMPTY_COMMAND",
            f"Empty command. Try '{balance.COMMAND_NAMESPACE} help'.",
        )

    try:
        tokens = shlex.split(stripped, posix=True)
    except ValueError as exc:
        return None, _usage_error(
            "UNBALANCED_QUOTES",
            f"Could not parse quotes in command: {exc}.",
        )

    if not tokens or tokens[0] != balance.COMMAND_NAMESPACE:
        return None, _usage_error(
            "INVALID_NAMESPACE",
            f"Commands must start with '{balance.COMMAND_NAMESPACE}' (e.g. '{balance.COMMAND_NAMESPACE} help').",
        )

    if len(tokens) == 1:
        spec = COMMAND_SPECS["help"]
        return ParsedCommand(subcommand="help", action=spec.action, payload={}), None

    subcmd = tokens[1].casefold()
    args = tokens[2:]

    spec = COMMAND_SPECS.get(subcmd)
    if spec is None:
        matches = difflib.get_close_matches(subcmd, list(COMMAND_SPECS.keys()), n=1, cutoff=0.5)
        suggestion = (
            f" Did you mean '{balance.COMMAND_NAMESPACE} {matches[0]}'?"
            if matches
            else f" Run '{balance.COMMAND_NAMESPACE} help' for valid commands."
        )
        return None, ActionResult(
            ok=False,
            code="UNKNOWN_COMMAND",
            message=f"Unknown command '{balance.COMMAND_NAMESPACE} {subcmd}'.{suggestion}",
            data={"suggestion": matches[0]} if matches else {},
        )

    # Zero-arg commands
    if subcmd in ("help", "status", "party"):
        if args:
            return None, _usage_error("TOO_MANY_ARGUMENTS", f"'{subcmd}' takes no arguments.", spec=spec)
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload={}), None

    # Optional single positional arg commands
    if subcmd == "sheet":
        if len(args) > 1:
            return None, _usage_error("TOO_MANY_ARGUMENTS", "Expected at most one character_id.", spec=spec)
        payload = {"character_id": args[0]} if args else {}
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None

    if subcmd == "quests":
        if len(args) > 1:
            return None, _usage_error("TOO_MANY_ARGUMENTS", "Expected at most one track name.", spec=spec)
        payload = {"track": args[0]} if args else {}
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None

    if subcmd == "shop":
        if len(args) > 1:
            return None, _usage_error("TOO_MANY_ARGUMENTS", "Expected at most one slot name.", spec=spec)
        payload = {"slot": args[0]} if args else {}
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None

    if subcmd == "heal":
        if len(args) > 1:
            return None, _usage_error("TOO_MANY_ARGUMENTS", "Expected at most one character_id.", spec=spec)
        payload = {"character_id": args[0]} if args else {}
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None

    if subcmd in ("save", "load", "recover"):
        if len(args) > 1:
            return None, _usage_error("TOO_MANY_ARGUMENTS", "Expected at most one save directory.", spec=spec)
        payload = {"save_dir": args[0]} if args else {}
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None

    # Required single positional arg commands
    if subcmd in ("switch", "accept", "buy"):
        key_map = {"switch": "character_id", "accept": "quest_id", "buy": "item_id"}
        if len(args) != 1:
            return None, _usage_error("INVALID_ARGUMENT", f"Expected exactly one <{key_map[subcmd]}>.", spec=spec)
        return ParsedCommand(subcommand=subcmd, action=spec.action, payload={key_map[subcmd]: args[0]}), None

    # Structured flag/KV commands
    if subcmd == "create":
        payload, err = _parse_create_args(args, spec)
    elif subcmd == "verify":
        payload, err = _parse_verify_args(args, spec)
    elif subcmd == "confirm-quest":
        payload, err = _parse_confirm_quest_args(args, spec)
    elif subcmd == "equip":
        payload, err = _parse_equip_or_unequip_args(args, first_key="item_id", spec=spec)
    elif subcmd == "unequip":
        payload, err = _parse_equip_or_unequip_args(args, first_key="slot", spec=spec)
    else:  # pragma: no cover
        return None, _usage_error("UNKNOWN_COMMAND", f"Unhandled command {subcmd!r}.")

    if err is not None or payload is None:
        return None, err
    return ParsedCommand(subcommand=subcmd, action=spec.action, payload=payload), None


def execute_command(
    profile: Profile,
    raw_command: str,
    *,
    clock: Clock | None = None,
    rng: random.Random | None = None,
    save_dir: Path | str | None = None,
) -> ActionResult:
    """Parse a player-entered `/legends ...` command and route it through `dispatch`.

    Never bypasses `engine.dispatcher.dispatch`; always invokes with `caller_source="player"`.
    """
    parsed, err = parse_command(raw_command)
    if err is not None or parsed is None:
        assert err is not None
        return err
    return dispatch(
        profile,
        parsed.action,
        parsed.payload,
        caller_source="player",
        clock=clock,
        rng=rng,
        save_dir=save_dir,
    )


__all__ = [
    "COMMAND_SPECS",
    "CommandSpec",
    "ParsedCommand",
    "execute_command",
    "format_help_lines",
    "parse_command",
]
