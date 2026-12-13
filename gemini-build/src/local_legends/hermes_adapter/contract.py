"""Provisional HostAdapter contract for Local Legends (Milestone 9 Phase A).

ALL methods and types in this module are PROVISIONAL pending verification of
Hermes API open questions H-02 through H-10 (see `HERMES_API_QUESTIONS.md` and
`SPEC.md` §9). No method here claims to match the real Hermes API.

Security default:
    `map_origin_to_caller_source` is strictly default-deny: any unknown or
    unprovable event origin maps to `"llm"` (the least-privileged caller source),
    ensuring player-only authority actions (`complete_quest` via evidence or
    attestation, `buy_item`, `equip_item`, `unequip_slot`) and persistence
    actions can NEVER run on an ambiguous event.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


class EventOrigin(Enum):
    """Host-reported origin of an incoming command, tool call, or system event.

    Provisional pending H-08 verification: if a host cannot prove direct player
    origin, it MUST report `EventOrigin.UNKNOWN`.
    """

    DIRECT_PLAYER = "direct_player"
    LLM_TOOL_CALL = "llm_tool_call"
    SYSTEM_INTERNAL = "system_internal"
    UNKNOWN = "unknown"


def map_origin_to_caller_source(origin: Any) -> str:
    """Default-deny mapping from host `EventOrigin` to engine `caller_source`.

    - `DIRECT_PLAYER`   -> `"player"`
    - `SYSTEM_INTERNAL` -> `"system"`
    - `LLM_TOOL_CALL`   -> `"llm"`
    - `UNKNOWN` or any unrecognized value -> `"llm"` (least-privileged default)

    Because `"llm"` is forbidden from all authority and persistence actions in
    `engine.dispatcher`, ambiguous events can never execute quest completion,
    gold spending, gear changes, or save/load operations.
    """
    if origin is EventOrigin.DIRECT_PLAYER:
        return "player"
    if origin is EventOrigin.SYSTEM_INTERNAL:
        return "system"
    return "llm"


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Provisional host-agnostic LLM tool definition generated from engine schemas."""

    name: str
    action: str
    description: str
    parameters_schema: Mapping[str, Any]


CommandHandler = Callable[..., Any]


@runtime_checkable
class HostAdapter(Protocol):
    """Minimal provisional host interface required by Local Legends.

    Every method corresponds to an unverified Hermes open question (`H-02`–`H-10`)
    and will be bound to the real Hermes runtime in Milestone 9 Phase B once the
    checklist in `HERMES_API_QUESTIONS.md` is answered.
    """

    def register_command_handler(self, namespace: str, handler: CommandHandler) -> None:
        """Register a deterministic text command handler (provisional — H-03)."""
        ...

    def register_tools(self, tools: tuple[ToolSpec, ...]) -> None:
        """Register read-only and conversational LLM tools (provisional — H-04)."""
        ...

    def set_system_prompt_context(self, context: str) -> None:
        """Inject Sage's system prompt and state snapshot (provisional — H-06)."""
        ...

    def get_persistent_data_dir(self) -> Path | None:
        """Return external persistent data dir, or None for OS default (provisional — H-05)."""
        ...

    def get_event_origin(self, raw_event: Any) -> EventOrigin:
        """Report provable origin of an incoming host event (provisional — H-08)."""
        ...

    def emit_text(self, text: str) -> None:
        """Emit plain-text / Markdown output directly to the player (provisional — H-10)."""
        ...


__all__ = [
    "CommandHandler",
    "EventOrigin",
    "HostAdapter",
    "ToolSpec",
    "map_origin_to_caller_source",
]
