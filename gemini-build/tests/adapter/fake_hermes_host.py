"""In-memory FakeHermesHost for testing Milestone 9 Phase A (tests only).

Implements `local_legends.hermes_adapter.contract.HostAdapter` without inventing
or calling any real Hermes runtime APIs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from local_legends.hermes_adapter.contract import (
    CommandHandler,
    EventOrigin,
    ToolSpec,
)
from local_legends.hermes_adapter.session import LocalLegendsSession


@dataclass(frozen=True, slots=True)
class FakeHostEvent:
    """Simulated incoming host event carrying a host-attested origin tag."""

    origin: Any
    payload: Any = None


class FakeHermesHost:
    """In-memory fake host recording registrations, prompt updates, and emitted text."""

    def __init__(self, persistent_data_dir: Path | None = None) -> None:
        self._persistent_data_dir = persistent_data_dir
        self.command_handlers: dict[str, CommandHandler] = {}
        self.registered_tools: tuple[ToolSpec, ...] = ()
        self.system_prompt_history: list[str] = []
        self.emitted_texts: list[str] = []

    # ---- HostAdapter protocol methods ----

    def register_command_handler(self, namespace: str, handler: CommandHandler) -> None:
        self.command_handlers[namespace] = handler

    def register_tools(self, tools: tuple[ToolSpec, ...]) -> None:
        self.registered_tools = tuple(tools)

    def set_system_prompt_context(self, context: str) -> None:
        self.system_prompt_history.append(context)

    def get_persistent_data_dir(self) -> Path | None:
        return self._persistent_data_dir

    def get_event_origin(self, raw_event: Any) -> EventOrigin:
        if isinstance(raw_event, FakeHostEvent) and isinstance(raw_event.origin, EventOrigin):
            return raw_event.origin
        return EventOrigin.UNKNOWN

    def emit_text(self, text: str) -> None:
        self.emitted_texts.append(text)

    # ---- Test simulation helpers ----

    @property
    def latest_system_prompt(self) -> str | None:
        return self.system_prompt_history[-1] if self.system_prompt_history else None

    @property
    def latest_emitted_text(self) -> str | None:
        return self.emitted_texts[-1] if self.emitted_texts else None

    def send_command(
        self,
        raw_command: str,
        *,
        origin: Any = EventOrigin.DIRECT_PLAYER,
        namespace: str = "/legends",
    ) -> Any:
        """Simulate sending a text command with a specific raw host event origin."""
        handler = self.command_handlers[namespace]
        event = FakeHostEvent(origin=origin, payload=raw_command)
        return handler(raw_command, raw_event=event)

    def send_direct_player_command(self, raw_command: str) -> Any:
        return self.send_command(raw_command, origin=EventOrigin.DIRECT_PLAYER)

    def send_llm_command(self, raw_command: str) -> Any:
        return self.send_command(raw_command, origin=EventOrigin.LLM_TOOL_CALL)

    def send_unknown_origin_command(self, raw_command: str) -> Any:
        return self.send_command(raw_command, origin=EventOrigin.UNKNOWN)

    def invoke_llm_tool(
        self,
        session: LocalLegendsSession,
        tool_name: str,
        payload: Mapping[str, Any] | str,
    ) -> Any:
        """Simulate an LLM tool invocation routed to the session."""
        return session.handle_tool_call(tool_name, payload)

    def send_system_probe(
        self,
        session: LocalLegendsSession,
        quest_id: str,
        probe_result: Mapping[str, Any],
        *,
        target_key: str | None = None,
        origin: Any = EventOrigin.SYSTEM_INTERNAL,
    ) -> Any:
        """Simulate a host system-probe event routed to the session."""
        event = FakeHostEvent(origin=origin, payload=probe_result)
        return session.handle_system_probe(
            quest_id,
            probe_result,
            target_key=target_key,
            raw_event=event,
        )
