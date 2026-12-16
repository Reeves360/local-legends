"""Thin host-agnostic session glue delegating strictly to engine.dispatcher and sage.

Responsibilities:
- Owns one loaded `Profile` instance (loading on `start()`; missing save begins
  a clean onboarding state without writing to disk).
- Routes ALL state reads/mutations through `engine.dispatcher.dispatch` — never
  bypasses the dispatcher and contains zero game rules, prices, XP math, or
  quest logic.
- Persists via `dispatch(..., "save_profile", ...)` after every successful
  state-changing action, and NEVER saves after a failed action.
- Enforces default-deny `EventOrigin` mapping: `/legends ...` commands run as
  `caller_source="player"` ONLY when the host reports `EventOrigin.DIRECT_PLAYER`;
  LLM tool calls always run as `caller_source="llm"`.
- Combines optional Sage narration with deterministic `[Engine]` footers/views,
  falling back cleanly to `sage.renderer.render_fallback_response` when
  narration is absent or empty.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

from local_legends.engine import balance
from local_legends.engine.commands import parse_command
from local_legends.engine.dispatcher import dispatch
from local_legends.engine.models import ActionResult, Profile
from local_legends.engine.validation import parse_json_payload
from local_legends.hermes_adapter.contract import (
    EventOrigin,
    HostAdapter,
    map_origin_to_caller_source,
)
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS, resolve_tool_action
from local_legends.sage.prompt import build_sage_context
from local_legends.sage.renderer import (
    render_engine_footer,
    render_fallback_response,
)

Clock = Callable[[], datetime]
NarratorFn = Callable[[str, ActionResult, str], str | None]

# State-changing actions that trigger automatic save upon success.
_AUTO_SAVE_ACTIONS: Final[frozenset[str]] = frozenset(
    {
        "create_character",
        "switch_character",
        "accept_quest",
        "complete_quest",
        "buy_item",
        "equip_item",
        "unequip_slot",
        "use_potion",
        "record_activity",
    }
)

# Direct player `/legends` actions that count as active local-LLM progression
# and therefore trigger an explicit `record_activity` HP reset after succeeding.
_ACTIVITY_RESET_ACTIONS: Final[frozenset[str]] = frozenset(
    {
        "create_character",
        "switch_character",
        "accept_quest",
        "complete_quest",
        "buy_item",
        "equip_item",
        "unequip_slot",
    }
)


# Read-only view result codes whose deterministic view should accompany narration.
_READ_ONLY_VIEW_CODES: Final[frozenset[str]] = frozenset(
    {"HELP", "STATUS", "SHEET", "PARTY", "QUESTS_LIST", "SHOP_LIST"}
)

# Provisional upper bound on LLM narration length; runaway/looping output falls back cleanly.
MAX_NARRATION_CHARS: Final[int] = 1200


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _now_utc_iso(clock: Clock | None) -> str:
    now = (clock or _default_clock)()
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return now.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_onboarding_profile(clock: Clock | None, rng: random.Random) -> Profile:
    iso_now = _now_utc_iso(clock)
    return Profile(
        profile_id=f"prof_{rng.getrandbits(64):016x}",
        created_at=iso_now,
        updated_at=iso_now,
    )


class LocalLegendsSession:
    """Thin adapter session orchestrating HostAdapter, engine.dispatcher, and sage."""

    def __init__(
        self,
        host: HostAdapter,
        *,
        save_dir: Path | str | None = None,
        clock: Clock | None = None,
        rng: random.Random | None = None,
        narrator: NarratorFn | None = None,
    ) -> None:
        self.host = host
        self._explicit_save_dir = Path(save_dir) if save_dir is not None else None
        self.clock: Clock = clock if clock is not None else _default_clock
        self.rng = rng if rng is not None else random.Random()
        self.narrator = narrator
        self.profile: Profile = _new_onboarding_profile(self.clock, self.rng)
        self.last_load_result: ActionResult | None = None
        self.last_save_result: ActionResult | None = None
        self._started = False

    @property
    def save_dir(self) -> Path | None:
        if self._explicit_save_dir is not None:
            return self._explicit_save_dir
        return self.host.get_persistent_data_dir()

    def start(self) -> ActionResult:
        """Load existing save (or start onboarding) and register host bindings."""
        load_res = dispatch(
            self.profile,
            "load_profile",
            {},
            caller_source="system",
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        self.last_load_result = load_res

        if load_res.code == "NO_SAVE_FOUND":
            # Clean onboarding state — nothing written to disk until first mutation.
            self.profile = _new_onboarding_profile(self.clock, self.rng)
            startup_result = ActionResult(
                ok=True,
                code="ONBOARDING_STARTED",
                message=(
                    f"Welcome to Local Legends! Run '{balance.COMMAND_NAMESPACE} create' "
                    "to create your first adventurer."
                ),
            )
        elif load_res.ok:
            startup_result = load_res
            if load_res.data.get("decay_applied"):
                self._auto_save_if_needed("record_activity", load_res)
        else:
            # Corrupt save or unsupported future version: surface error without overwriting disk.
            startup_result = load_res
            self.host.emit_text(
                render_fallback_response(load_res, self.profile, clock=self.clock)
            )

        self.host.register_command_handler(
            balance.COMMAND_NAMESPACE, self.handle_text_command
        )
        self.host.register_tools(LLM_TOOL_SPECS)
        self._sync_sage_context(last_result=startup_result)
        self._started = True
        return startup_result

    def _sync_sage_context(self, *, last_result: ActionResult | None = None) -> str:
        context = build_sage_context(
            self.profile, last_result=last_result, clock=self.clock
        )
        self.host.set_system_prompt_context(context)
        return context

    def _auto_save_if_needed(self, action: str, result: ActionResult) -> ActionResult | None:
        if not result.ok or action not in _AUTO_SAVE_ACTIONS:
            return None
        save_res = dispatch(
            self.profile,
            "save_profile",
            {},
            caller_source="system",
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        self.last_save_result = save_res
        return save_res

    def _compose_player_output(self, result: ActionResult) -> str:
        fallback = render_fallback_response(result, self.profile, clock=self.clock)
        if self.narrator is None:
            return fallback

        context = build_sage_context(
            self.profile, last_result=result, clock=self.clock
        )
        try:
            narration = self.narrator(context, result, fallback)
        except Exception:
            narration = None

        if not isinstance(narration, str):
            return fallback
        cleaned = narration.strip()
        if not cleaned or len(cleaned) > MAX_NARRATION_CHARS:
            return fallback

        footer = render_engine_footer(result, profile=self.profile)
        if result.ok and result.code in _READ_ONLY_VIEW_CODES:
            return f"{cleaned}\n\n{fallback}\n\n{footer}"
        return f"{cleaned}\n\n{footer}"

    def record_llm_activity(self) -> ActionResult:
        """Record verified local-LLM stack activity (`caller_source='system'`) and reset party HP."""
        if not self.profile.characters:
            return ActionResult(
                ok=True,
                code="NO_CHARACTERS",
                message="No party members yet; skipping activity reset.",
                data={"decay_applied": False, "hp_reset": False},
            )
        act_res = dispatch(
            self.profile,
            "record_activity",
            {"timestamp": _now_utc_iso(self.clock)},
            caller_source="system",
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        if act_res.ok and (act_res.data.get("decay_applied") or act_res.data.get("hp_reset")):
            self._auto_save_if_needed("record_activity", act_res)
        return act_res

    def handle_text_command(
        self,
        raw_command: str,
        *,
        origin: EventOrigin = EventOrigin.UNKNOWN,
        raw_event: Any = None,
    ) -> ActionResult:
        """Handle an incoming `/legends ...` text command with default-deny origin check."""
        resolved_origin = (
            self.host.get_event_origin(raw_event) if raw_event is not None else origin
        )
        caller_source = map_origin_to_caller_source(resolved_origin)

        parsed, parse_err = parse_command(raw_command)
        if parse_err is not None or parsed is None:
            assert parse_err is not None
            self.host.emit_text(
                render_fallback_response(parse_err, self.profile, clock=self.clock)
            )
            return parse_err

        result = dispatch(
            self.profile,
            parsed.action,
            parsed.payload,
            caller_source=caller_source,
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        if (
            result.ok
            and caller_source == "player"
            and parsed.action in _ACTIVITY_RESET_ACTIONS
            and self.profile.characters
        ):
            act_res = self.record_llm_activity()
            if act_res.ok and act_res.events:
                result = ActionResult(
                    ok=result.ok,
                    code=result.code,
                    message=result.message,
                    events=(*result.events, *act_res.events),
                    data=dict(result.data),
                )
        elif result.ok and any(ev.event_type == "PARTY_HP_DECAYED" for ev in result.events):
            # Persist decayed HP discovered during a read-only inspection (e.g. /legends status).
            self._auto_save_if_needed("record_activity", result)

        self._auto_save_if_needed(parsed.action, result)
        self._sync_sage_context(last_result=result)
        self.host.emit_text(self._compose_player_output(result))
        return result

    def handle_tool_call(
        self,
        tool_name: str,
        payload: Mapping[str, Any] | str,
    ) -> ActionResult:
        """Handle an LLM tool call strictly as `caller_source='llm'`."""
        action = resolve_tool_action(tool_name)
        if action is None:
            return ActionResult(
                ok=False,
                code="UNKNOWN_TOOL",
                message=(
                    f"Tool {tool_name!r} is not exposed to the LLM. "
                    "Authority and persistence actions must be run by the player."
                ),
                data={"exposed_tools": [spec.name for spec in LLM_TOOL_SPECS]},
            )

        if isinstance(payload, str):
            parsed_payload, parse_err = parse_json_payload(payload)
            if parse_err is not None or parsed_payload is None:
                assert parse_err is not None
                msg = (
                    f"{parse_err.message} {parse_err.hint}".strip()
                    if parse_err.hint
                    else parse_err.message
                )
                return ActionResult(ok=False, code=parse_err.code, message=msg)
            call_payload: Any = parsed_payload
        else:
            call_payload = payload

        result = dispatch(
            self.profile,
            action,
            call_payload,
            caller_source="llm",
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        self._auto_save_if_needed(action, result)
        if result.ok:
            self._sync_sage_context(last_result=result)
        return result

    def handle_system_probe(
        self,
        quest_id: str,
        probe_result: Mapping[str, Any],
        *,
        target_key: str | None = None,
        origin: EventOrigin = EventOrigin.SYSTEM_INTERNAL,
        raw_event: Any = None,
    ) -> ActionResult:
        """Handle a host-originated automated probe check with default-deny origin check."""
        resolved_origin = (
            self.host.get_event_origin(raw_event) if raw_event is not None else origin
        )
        caller_source = map_origin_to_caller_source(resolved_origin)
        payload: dict[str, Any] = {
            "quest_id": quest_id,
            "verification_mode": "automated_probe",
            "probe_result": probe_result,
        }
        if target_key is not None:
            payload["target_key"] = target_key

        result = dispatch(
            self.profile,
            "complete_quest",
            payload,
            caller_source=caller_source,
            clock=self.clock,
            rng=self.rng,
            save_dir=self.save_dir,
        )
        self._auto_save_if_needed("complete_quest", result)
        if result.ok:
            self._sync_sage_context(last_result=result)
        return result


__all__ = [
    "Clock",
    "LocalLegendsSession",
    "MAX_NARRATION_CHARS",
    "NarratorFn",
]
