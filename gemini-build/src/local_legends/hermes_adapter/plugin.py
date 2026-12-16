"""Real Hermes 1.0.2 plugin wiring for Local Legends (Milestone 9 Phase B).

Built strictly from verified local Hermes 1.0.2 source (`HERMES_API_ANSWERS.md`):
- Slash command: `ctx.register_command("legends", ...)` -> `EventOrigin.DIRECT_PLAYER`
- LLM tools: `ctx.register_tool(...)` for the exact 9 non-authority `LLM_TOOL_SPECS`
- Persistent data dir: `plugins.plugin_storage.plugin_data_dir("local-legends")`
  resolved fresh on every operation (never cached across profile switches), with
  `LOCAL_LEGENDS_SAVE_DIR` override taking precedence
- Static Sage persona: `ctx.register_system_prompt_section(...)` (`max_chars=2000`)
- Dynamic per-turn snapshot: `ctx.register_hook("pre_llm_call", ...)` returning `{"context": ...}`
- Authoritative `[Engine]` footer: `ctx.register_hook("transform_llm_output", ..., hold_stream=True)`
  which returns `None` when no Local Legends tool ran that turn and catches all exceptions
- Unload cleanup: `ctx.on_unload(...)`

Zero game logic lives here; all rules, validation, and persistence delegate strictly
through `LocalLegendsSession` -> `engine.dispatcher` -> `sage`.
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from local_legends.engine import balance
from local_legends.engine.models import ActionResult, Profile
from local_legends.hermes_adapter.contract import CommandHandler, EventOrigin, ToolSpec
from local_legends.hermes_adapter.session import (
    MAX_NARRATION_CHARS,
    Clock,
    LocalLegendsSession,
)
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS
from local_legends.sage.prompt import build_sage_system_prompt, build_state_snapshot
from local_legends.sage.renderer import render_engine_footer, render_fallback_response

HERMES_PLUGIN_NAME: Final[str] = "local-legends"
HERMES_PLUGIN_TOOLSET: Final[str] = "local_legends"
HERMES_COMMAND_NAME: Final[str] = balance.COMMAND_NAMESPACE.lstrip("/")
SAGE_PROMPT_SECTION_ID: Final[str] = "local-legends.sage-persona"
SAGE_PROMPT_SECTION_MAX_CHARS: Final[int] = 2000
HERMES_REGISTERED_HOOKS: Final[tuple[str, ...]] = (
    "pre_llm_call",
    "transform_llm_output",
)
_MAX_TRACKED_TURNS: Final[int] = 64
_TURN_OUTCOME_TTL_SECONDS: Final[float] = 600.0

SaveDirResolver = Callable[[], Path | None]


def resolve_hermes_save_dir() -> Path | None:
    """Resolve the active persistent save directory without caching across profile switches.

    Resolution order:
    1. `LOCAL_LEGENDS_SAVE_DIR` environment variable override (always wins).
    2. `plugins.plugin_storage.plugin_data_dir("local-legends")` when running inside Hermes
       (re-evaluated on every call so Hermes profile switches stay isolated).
    3. `None` outside Hermes (delegating to `storage.save_store`'s OS user-data default).
    """
    env_override = os.environ.get("LOCAL_LEGENDS_SAVE_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    try:
        from plugins.plugin_storage import plugin_data_dir
    except ImportError:
        return None
    return Path(plugin_data_dir(HERMES_PLUGIN_NAME))


class HermesHostAdapter:
    """Thin `HostAdapter` implementation backed by Hermes 1.0.2 runtime bindings."""

    def __init__(self, *, save_dir_resolver: SaveDirResolver = resolve_hermes_save_dir) -> None:
        self._save_dir_resolver = save_dir_resolver
        self.command_handlers: dict[str, CommandHandler] = {}
        self.registered_tools: tuple[ToolSpec, ...] = ()
        self.latest_system_prompt: str = ""
        self._emitted_buffer: list[str] = []

    def register_command_handler(self, namespace: str, handler: CommandHandler) -> None:
        self.command_handlers[namespace] = handler

    def register_tools(self, tools: tuple[ToolSpec, ...]) -> None:
        self.registered_tools = tuple(tools)

    def set_system_prompt_context(self, context: str) -> None:
        self.latest_system_prompt = context

    def get_persistent_data_dir(self) -> Path | None:
        return self._save_dir_resolver()

    def get_event_origin(self, raw_event: Any) -> EventOrigin:
        if isinstance(raw_event, EventOrigin):
            return raw_event
        return EventOrigin.UNKNOWN

    def emit_text(self, text: str) -> None:
        self._emitted_buffer.append(text)

    def drain_emitted_text(self) -> str:
        chunks = list(self._emitted_buffer)
        self._emitted_buffer.clear()
        return "\n\n".join(chunk for chunk in chunks if chunk)


class _TurnOutcome:
    """Snapshot of the most recent Local Legends tool result within a single LLM turn."""

    __slots__ = ("clock", "profile", "recorded_at", "result", "turn_id")

    def __init__(
        self,
        result: ActionResult,
        profile: Profile,
        clock: Clock | None,
        *,
        turn_id: str = "",
        recorded_at: float | None = None,
    ) -> None:
        self.result = result
        self.profile = profile
        self.clock = clock
        self.turn_id = turn_id
        self.recorded_at = time.monotonic() if recorded_at is None else recorded_at


class HermesPluginRuntime:
    """Profile-safe runtime glue connecting Hermes `ctx` callbacks to `LocalLegendsSession`."""

    def __init__(
        self,
        *,
        save_dir_resolver: SaveDirResolver = resolve_hermes_save_dir,
        clock: Clock | None = None,
        rng: random.Random | None = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._save_dir_resolver = save_dir_resolver
        self._clock = clock
        self._rng = rng
        self._monotonic = monotonic_fn
        self._lock = threading.RLock()
        self._sessions: dict[str, tuple[HermesHostAdapter, LocalLegendsSession]] = {}
        self._last_command_notice: dict[str, str] = {}
        self._turn_outcomes: OrderedDict[tuple[str, str], _TurnOutcome] = OrderedDict()
        self._active_session_turns: OrderedDict[str, str] = OrderedDict()
        self._unloaded = False

    def _profile_key_and_dir(self) -> tuple[str, Path | None]:
        resolved = self._save_dir_resolver()
        if resolved is None:
            return "__os_default__", None
        return str(resolved.resolve()), resolved

    def _get_host_and_session(self) -> tuple[str, HermesHostAdapter, LocalLegendsSession]:
        key, resolved_dir = self._profile_key_and_dir()
        existing = self._sessions.get(key)
        if existing is not None:
            return key, existing[0], existing[1]

        host = HermesHostAdapter(save_dir_resolver=self._save_dir_resolver)
        session = LocalLegendsSession(
            host,
            save_dir=resolved_dir,
            clock=self._clock,
            rng=self._rng,
        )
        session.start()
        host.drain_emitted_text()
        self._sessions[key] = (host, session)
        return key, host, session

    def _prune_stale_outcomes(self) -> None:
        """Evict expired outcomes so stale tool results never leak into later turns."""
        now = self._monotonic()
        expired = [
            key
            for key, outcome in self._turn_outcomes.items()
            if (now - outcome.recorded_at) > _TURN_OUTCOME_TTL_SECONDS
        ]
        for key in expired:
            self._turn_outcomes.pop(key, None)

    def _record_turn_outcome(
        self,
        *,
        session_id: Any,
        turn_id: Any,
        result: ActionResult,
        profile: Profile,
        clock: Clock | None,
    ) -> None:
        """Correlate a tool result using Hermes's real kwargs (`session_id` primary, `turn_id` fallback).

        Hermes 1.0.2 tool dispatch (`tools/calls.py:316-324`, `tools/registry.py:1028-1035`)
        injects `session_id` / `task_id` (not `turn_id`) into plugin tool handlers, whereas
        `transform_llm_output` (`agent/turn_finalizer.py:562-563`) receives both `session_id`
        and `turn_id`. Keying primarily on `("session", session_id)` — while recording the
        turn's `turn_id` seen in `pre_llm_call` (`agent/turn_context.py:980-984`), expiring
        stale entries, clearing on each new `pre_llm_call`, and consuming once in
        `on_transform_llm_output` — guarantees accurate footer attachment with zero cross-turn
        or cross-session leakage.
        """
        self._prune_stale_outcomes()
        clean_session = session_id.strip() if isinstance(session_id, str) else ""
        clean_turn = turn_id.strip() if isinstance(turn_id, str) else ""
        if clean_session:
            key = ("session", clean_session)
            effective_turn = clean_turn or self._active_session_turns.get(clean_session, "")
        elif clean_turn:
            key = ("turn", clean_turn)
            effective_turn = clean_turn
        else:
            return

        self._turn_outcomes[key] = _TurnOutcome(
            result=result,
            profile=profile,
            clock=clock,
            turn_id=effective_turn,
            recorded_at=self._monotonic(),
        )
        self._turn_outcomes.move_to_end(key)
        while len(self._turn_outcomes) > _MAX_TRACKED_TURNS:
            self._turn_outcomes.popitem(last=False)

    def handle_command(
        self,
        raw_args: str,
        *,
        session_id: str = "",
        session_key: str = "",
        platform: str = "",
        source: Any = None,
    ) -> str:
        """Handle `/legends ...` directly from a player (pre-LLM, never prints, never raises)."""
        del session_id, session_key, platform, source
        try:
            with self._lock:
                key, host, session = self._get_host_and_session()
                host.drain_emitted_text()
                cleaned = raw_args.strip() if isinstance(raw_args, str) else ""
                full_cmd = (
                    f"{balance.COMMAND_NAMESPACE} {cleaned}"
                    if cleaned
                    else f"{balance.COMMAND_NAMESPACE} help"
                )
                result = session.handle_text_command(
                    full_cmd, origin=EventOrigin.DIRECT_PLAYER
                )
                emitted = host.drain_emitted_text()
                status_label = "OK" if result.ok else "ERROR"
                self._last_command_notice[key] = (
                    f"[LAST ENGINE RESULT] {status_label} ({result.code}): {result.message}"
                )
                if emitted:
                    return emitted
                return render_fallback_response(result, session.profile, clock=session.clock)
        except Exception:
            return (
                "Local Legends encountered an internal error while handling that command. "
                f"Try '{balance.COMMAND_NAMESPACE} help'."
            )

    def make_tool_handler(self, tool_name: str) -> Callable[..., str]:
        """Build a JSON-returning Hermes tool handler strictly routed as `LLM_TOOL_CALL`."""

        def _tool_handler(args: Any = None, **kwargs: Any) -> str:
            try:
                with self._lock:
                    _key, _host, session = self._get_host_and_session()
                    payload: Mapping[str, Any] | str
                    if args is None:
                        payload = {}
                    elif isinstance(args, (Mapping, str)):
                        payload = args
                    else:
                        return json.dumps(
                            {
                                "ok": False,
                                "code": "INVALID_PAYLOAD",
                                "error": "Tool arguments must be a JSON object.",
                            },
                            sort_keys=True,
                        )
                    result = session.handle_tool_call(tool_name, payload)
                    self._record_turn_outcome(
                        session_id=kwargs.get("session_id"),
                        turn_id=kwargs.get("turn_id"),
                        result=result,
                        profile=session.profile,
                        clock=session.clock,
                    )
                    footer = render_engine_footer(result, profile=session.profile)
                    return json.dumps(
                        {
                            "ok": result.ok,
                            "code": result.code,
                            "message": result.message,
                            "data": dict(result.data),
                            "events": [ev.to_dict() for ev in result.events],
                            "engine_footer": footer,
                        },
                        sort_keys=True,
                    )
            except Exception:
                return json.dumps(
                    {
                        "ok": False,
                        "code": "TOOL_ERROR",
                        "error": "Local Legends encountered an internal error while running this tool.",
                    },
                    sort_keys=True,
                )

        _tool_handler.__name__ = f"handle_{tool_name}"
        return _tool_handler

    def on_pre_llm_call(
        self,
        *,
        session_id: str = "",
        turn_id: str = "",
        **kwargs: Any,
    ) -> dict[str, str] | None:
        """Inject the compact read-only state snapshot once per turn (fail-open).

        Also clears any stale unconsumed tool outcome for `session_id` at the start of
        each new turn and records the active `turn_id` for that session so a prior
        interrupted turn can never leak its footer into a later turn.
        """
        del kwargs
        try:
            with self._lock:
                self._prune_stale_outcomes()
                clean_session = session_id.strip() if isinstance(session_id, str) else ""
                clean_turn = turn_id.strip() if isinstance(turn_id, str) else ""
                if clean_session:
                    # A brand new turn is starting in this session: discard any stale outcome.
                    self._turn_outcomes.pop(("session", clean_session), None)
                    if clean_turn:
                        self._active_session_turns[clean_session] = clean_turn
                        self._active_session_turns.move_to_end(clean_session)
                        while len(self._active_session_turns) > _MAX_TRACKED_TURNS:
                            self._active_session_turns.popitem(last=False)
                    else:
                        self._active_session_turns.pop(clean_session, None)

                key, _host, session = self._get_host_and_session()
                activity_notice = ""
                if session.profile.characters:
                    act_res = session.record_llm_activity()
                    if act_res.ok and (
                        act_res.data.get("decay_applied") or act_res.data.get("hp_reset")
                    ):
                        activity_notice = render_engine_footer(
                            act_res, profile=session.profile
                        )
                        if clean_session or clean_turn:
                            self._record_turn_outcome(
                                session_id=clean_session,
                                turn_id=clean_turn,
                                result=act_res,
                                profile=session.profile,
                                clock=session.clock,
                            )

                snapshot = build_state_snapshot(session.profile, clock=session.clock)
                notice = self._last_command_notice.pop(key, "")
                parts = [snapshot]
                if activity_notice:
                    parts.append(activity_notice)
                if notice:
                    parts.append(notice)
                return {"context": "\n\n".join(parts)}
        except Exception:
            return None

    def _consume_turn_outcome(
        self, *, session_id: str, turn_id: str
    ) -> _TurnOutcome | None:
        """Consume at most one matching non-stale tool outcome for this turn."""
        self._prune_stale_outcomes()
        clean_session = session_id.strip() if isinstance(session_id, str) else ""
        clean_turn = turn_id.strip() if isinstance(turn_id, str) else ""

        if clean_session:
            outcome = self._turn_outcomes.pop(("session", clean_session), None)
            if outcome is not None:
                # Double-guard: if both sides know a turn_id and they differ, discard stale outcome.
                if outcome.turn_id and clean_turn and outcome.turn_id != clean_turn:
                    return None
                return outcome

        if clean_turn:
            return self._turn_outcomes.pop(("turn", clean_turn), None)

        return None

    def on_transform_llm_output(
        self,
        *,
        response_text: str = "",
        session_id: str = "",
        turn_id: str = "",
        **kwargs: Any,
    ) -> str | None:
        """Append authoritative `[Engine]` footer ONLY for turns where a Local Legends tool ran.

        Registered with `hold_stream=True`: must NEVER raise (raising causes Hermes to
        withhold the reply) and MUST return `None` when no Local Legends tool ran that turn
        so non-game replies pass through completely untouched.
        """
        del kwargs
        try:
            with self._lock:
                outcome = self._consume_turn_outcome(
                    session_id=session_id, turn_id=turn_id
                )
            if outcome is None:
                return None

            footer = render_engine_footer(outcome.result, profile=outcome.profile)
            if not isinstance(response_text, str):
                return render_fallback_response(
                    outcome.result, outcome.profile, clock=outcome.clock
                )
            cleaned = response_text.strip()
            if not cleaned or len(cleaned) > MAX_NARRATION_CHARS:
                return render_fallback_response(
                    outcome.result, outcome.profile, clock=outcome.clock
                )
            if footer in cleaned:
                return cleaned
            return f"{cleaned}\n\n{footer}"
        except Exception:
            return None

    def unload(self) -> None:
        """Release in-memory sessions and per-turn caches on plugin unload."""
        with self._lock:
            self._sessions.clear()
            self._last_command_notice.clear()
            self._turn_outcomes.clear()
            self._active_session_turns.clear()
            self._unloaded = True


def register(
    ctx: Any,
    *,
    save_dir_resolver: SaveDirResolver = resolve_hermes_save_dir,
    clock: Clock | None = None,
    rng: random.Random | None = None,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> HermesPluginRuntime:
    """Register Local Legends with Hermes 1.0.2 `PluginContext` (`ctx`)."""
    runtime = HermesPluginRuntime(
        save_dir_resolver=save_dir_resolver,
        clock=clock,
        rng=rng,
        monotonic_fn=monotonic_fn,
    )

    ctx.register_command(
        HERMES_COMMAND_NAME,
        handler=runtime.handle_command,
        description="Local Legends RPG commands (/legends help)",
        args_hint="<subcommand> [args...]",
        argument_mode="mixed",
    )

    for spec in LLM_TOOL_SPECS:
        ctx.register_tool(
            name=spec.name,
            toolset=HERMES_PLUGIN_TOOLSET,
            schema={
                "name": spec.name,
                "description": spec.description,
                "parameters": dict(spec.parameters_schema),
            },
            handler=runtime.make_tool_handler(spec.name),
            description=spec.description,
        )

    ctx.register_system_prompt_section(
        SAGE_PROMPT_SECTION_ID,
        build_sage_system_prompt(),
        position="after_memory",
        max_chars=SAGE_PROMPT_SECTION_MAX_CHARS,
    )

    ctx.register_hook("pre_llm_call", runtime.on_pre_llm_call)
    ctx.register_hook(
        "transform_llm_output",
        runtime.on_transform_llm_output,
        hold_stream=True,
    )

    ctx.on_unload(runtime.unload)
    return runtime


__all__ = [
    "HERMES_COMMAND_NAME",
    "HERMES_PLUGIN_NAME",
    "HERMES_PLUGIN_TOOLSET",
    "HERMES_REGISTERED_HOOKS",
    "HermesHostAdapter",
    "HermesPluginRuntime",
    "SAGE_PROMPT_SECTION_ID",
    "SAGE_PROMPT_SECTION_MAX_CHARS",
    "SaveDirResolver",
    "register",
    "resolve_hermes_save_dir",
]
