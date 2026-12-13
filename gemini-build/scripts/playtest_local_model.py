#!/usr/bin/env python3
"""Opt-in live modest-model playtest harness for Local Legends (stdlib only).

Talks to any local OpenAI-compatible `/chat/completions` endpoint (Ollama,
LM Studio, llama.cpp server, etc.) using ONLY Python's standard library.
No API key is required or stored, no Hermes APIs are used, and no game logic
is duplicated here — all state changes flow strictly through `LocalLegendsSession`
and the 9 non-authority LLM tools generated from `hermes_adapter.tools`.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

# Allow running directly as `python scripts/playtest_local_model.py` from repo root.
_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from local_legends.engine import balance  # noqa: E402
from local_legends.hermes_adapter.contract import (  # noqa: E402
    CommandHandler,
    EventOrigin,
    ToolSpec,
)
from local_legends.hermes_adapter.session import LocalLegendsSession  # noqa: E402
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS  # noqa: E402
from local_legends.sage.prompt import (  # noqa: E402
    build_sage_context,
    build_sage_system_prompt,
    build_state_snapshot,
)

DEFAULT_BASE_URL: Final[str] = "http://127.0.0.1:11434/v1"
DEFAULT_MODEL: Final[str] = "qwen2.5:7b"
DEFAULT_TIMEOUT_SECONDS: Final[float] = 60.0
DEFAULT_MAX_RETRIES_PER_STEP: Final[int] = 1

_MALFORMED_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "MALFORMED_JSON",
        "INVALID_JSON",
        "INVALID_PAYLOAD_TYPE",
        "EXTRA_FIELDS_NOT_ALLOWED",
        "MISSING_REQUIRED_FIELD",
        "MISSING_REQUIRED_FIELDS",
        "FORBIDDEN_PARAMETER",
        "INVALID_FIELD_TYPE",
        "INVALID_FIELD_VALUE",
        "INVALID_VALUE",
        "INVALID_CHARACTERS",
        "TOO_LONG",
    }
)

_DIRECT_PLAYER_VERIFY_CMD: Final[str] = (
    '/legends verify forge_install_harness harness_or_tool=ollama '
    'output_snippet="ollama version is 0.5.7"'
)


class _DirectPlayerEvent:
    """Private sentinel marking scripted direct player commands."""


class _PlaytestHost:
    """Minimal in-memory HostAdapter implementation for the playtest harness."""

    def __init__(self, persistent_data_dir: Path) -> None:
        self._persistent_data_dir = persistent_data_dir
        self.command_handlers: dict[str, CommandHandler] = {}
        self.registered_tools: tuple[ToolSpec, ...] = ()
        self.latest_system_prompt: str = ""
        self.emitted_texts: list[str] = []

    def register_command_handler(self, namespace: str, handler: CommandHandler) -> None:
        self.command_handlers[namespace] = handler

    def register_tools(self, tools: tuple[ToolSpec, ...]) -> None:
        self.registered_tools = tuple(tools)

    def set_system_prompt_context(self, context: str) -> None:
        self.latest_system_prompt = context

    def get_persistent_data_dir(self) -> Path | None:
        return self._persistent_data_dir

    def get_event_origin(self, raw_event: Any) -> EventOrigin:
        if isinstance(raw_event, _DirectPlayerEvent):
            return EventOrigin.DIRECT_PLAYER
        return EventOrigin.UNKNOWN

    def emit_text(self, text: str) -> None:
        self.emitted_texts.append(text)

    def send_direct_player_command(self, raw_command: str) -> Any:
        handler = self.command_handlers[balance.COMMAND_NAMESPACE]
        return handler(raw_command, raw_event=_DirectPlayerEvent())


@dataclass(frozen=True, slots=True)
class PlaytestConfig:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    output_dir: Path | None = None
    save_dir: Path | None = None
    max_retries_per_step: int = DEFAULT_MAX_RETRIES_PER_STEP
    max_tokens: int | None = None
    reasoning_effort: str | None = None
    seed: int = 42


@dataclass(slots=True)
class PlaytestSummary:
    model: str
    base_url: str
    turns: int = 0
    retries_used: int = 0
    tool_calls_succeeded: int = 0
    tool_calls_failed: int = 0
    malformed_tool_calls: int = 0
    authority_or_unknown_tool_attempts: int = 0
    plain_text_replies: int = 0
    network_or_protocol_errors: int = 0
    total_latency_ms: float = 0.0
    average_latency_ms: float = 0.0
    persona_chars: int = 0
    snapshot_chars: int = 0
    combined_prompt_chars: int = 0
    scenario_completed: bool = False
    error_message: str | None = None
    transcript_path: str = ""
    save_dir: str = ""


def _utc_iso_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _is_within_directory(candidate: Path, parent: Path) -> bool:
    try:
        candidate.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _ensure_outside_package_tree(path: Path, label: str) -> None:
    package_dir = _SRC_DIR / "local_legends"
    if package_dir.is_dir() and _is_within_directory(path, package_dir):
        raise ValueError(
            f"{label} ({path}) must not be inside the package directory ({package_dir})."
        )


def _openai_tools_payload(specs: tuple[ToolSpec, ...]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": dict(spec.parameters_schema),
            },
        }
        for spec in specs
    ]


class _TranscriptWriter:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Truncate fresh transcript at start of run.
        self.path.write_text("", encoding="utf-8")

    def append(self, record: Mapping[str, Any]) -> None:
        line = json.dumps(dict(record), ensure_ascii=False, sort_keys=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()


class _EndpointError(Exception):
    """Structured non-traceback error for HTTP, timeout, or non-JSON failures."""


def _is_loopback_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}


def _post_chat_completion(
    *,
    base_url: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    timeout: float,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
) -> tuple[dict[str, Any], float, int]:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    body_obj: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    if max_tokens is not None:
        body_obj["max_tokens"] = max_tokens
    if reasoning_effort is not None:
        body_obj["reasoning_effort"] = reasoning_effort
    raw_body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=raw_body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if _is_loopback_url(endpoint)
        else urllib.request.build_opener()
    )
    start = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw_resp = resp.read()
    except urllib.error.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:240]
        except Exception:
            pass
        raise _EndpointError(
            f"HTTP {exc.code} from {endpoint} after {elapsed_ms:.1f}ms: {detail or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raise _EndpointError(
            f"Connection/network error contacting {endpoint} after {elapsed_ms:.1f}ms: {exc.reason}"
        ) from exc
    except (TimeoutError, http.client.HTTPException, OSError) as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raise _EndpointError(
            f"Request failed contacting {endpoint} after {elapsed_ms:.1f}ms: {exc}"
        ) from exc

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    try:
        decoded = raw_resp.decode("utf-8")
        parsed = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        preview = raw_resp[:160].decode("utf-8", errors="replace")
        raise _EndpointError(
            f"Non-JSON response from {endpoint} after {elapsed_ms:.1f}ms: {preview!r}"
        ) from exc

    if not isinstance(parsed, dict):
        raise _EndpointError(
            f"Unexpected JSON response type ({type(parsed).__name__}) from {endpoint}."
        )
    return parsed, elapsed_ms, len(raw_body)


def _extract_assistant_message(
    response: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], int, dict[str, int]]:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise _EndpointError("Response JSON missing non-empty 'choices' list.")
    first = choices[0]
    if not isinstance(first, dict) or not isinstance(first.get("message"), dict):
        raise _EndpointError("Response JSON missing 'choices[0].message' object.")
    msg = first["message"]
    content = msg.get("content")
    text = content if isinstance(content, str) else ""
    reasoning_raw = msg.get("reasoning")
    if not isinstance(reasoning_raw, str):
        reasoning_raw = msg.get("reasoning_content")
    reasoning_chars = len(reasoning_raw) if isinstance(reasoning_raw, str) else 0
    raw_calls = msg.get("tool_calls")
    calls: list[dict[str, Any]] = []
    if isinstance(raw_calls, list):
        for item in raw_calls:
            if isinstance(item, dict):
                calls.append(item)
    usage: dict[str, int] = {}
    raw_usage = response.get("usage")
    if isinstance(raw_usage, dict):
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            val = raw_usage.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                usage[key] = val
    return text, calls, reasoning_chars, usage


def _execute_llm_step(
    *,
    step_name: str,
    user_prompt: str,
    host: _PlaytestHost,
    session: LocalLegendsSession,
    config: PlaytestConfig,
    tools_payload: list[dict[str, Any]],
    transcript: _TranscriptWriter,
    summary: PlaytestSummary,
    expected_actions: frozenset[str] = frozenset(),
) -> dict[str, int]:
    """Run one scripted LLM turn (with optional retry on tool error), updating metrics."""
    succeeded_actions: dict[str, int] = {}
    conversation: list[dict[str, Any]] = [{"role": "user", "content": user_prompt}]

    max_attempts = 1 + max(0, config.max_retries_per_step)
    for attempt in range(max_attempts):
        persona = build_sage_system_prompt(concise_mode=session.profile.preferences.concise_mode)
        snapshot = build_state_snapshot(session.profile)
        system_context = host.latest_system_prompt or build_sage_context(session.profile)
        combined_len = len(persona) + 2 + len(snapshot)

        summary.persona_chars = max(summary.persona_chars, len(persona))
        summary.snapshot_chars = max(summary.snapshot_chars, len(snapshot))
        summary.combined_prompt_chars = max(summary.combined_prompt_chars, combined_len)

        messages = [{"role": "system", "content": system_context}, *conversation]
        prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)

        summary.turns += 1
        if attempt > 0:
            summary.retries_used += 1
        try:
            response, latency_ms, _ = _post_chat_completion(
                base_url=config.base_url,
                model=config.model,
                messages=messages,
                tools=tools_payload,
                timeout=config.timeout,
                max_tokens=config.max_tokens,
                reasoning_effort=config.reasoning_effort,
            )
            assistant_text, tool_calls, reasoning_chars, usage = _extract_assistant_message(
                response
            )
        except _EndpointError as exc:
            summary.network_or_protocol_errors += 1
            summary.error_message = str(exc)
            transcript.append(
                {
                    "timestamp": _utc_iso_now(),
                    "step": step_name,
                    "attempt": attempt + 1,
                    "kind": "network_error",
                    "prompt_chars": prompt_chars,
                    "combined_prompt_chars": combined_len,
                    "error": str(exc),
                }
            )
            raise

        summary.total_latency_ms += latency_ms
        turn_record: dict[str, Any] = {
            "timestamp": _utc_iso_now(),
            "step": step_name,
            "attempt": attempt + 1,
            "kind": "llm_turn",
            "prompt_chars": prompt_chars,
            "persona_chars": len(persona),
            "snapshot_chars": len(snapshot),
            "combined_prompt_chars": combined_len,
            "latency_ms": round(latency_ms, 2),
            "assistant_text": assistant_text[:500],
            "reasoning_chars": reasoning_chars,
            "tool_call_count": len(tool_calls),
        }
        if usage:
            turn_record["usage"] = usage
        transcript.append(turn_record)

        if not tool_calls:
            summary.plain_text_replies += 1
            return succeeded_actions

        # Execute every returned tool call strictly via session.handle_tool_call (caller_source="llm").
        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": assistant_text or None,
            "tool_calls": tool_calls,
        }
        conversation.append(assistant_msg)

        any_failure = False
        for idx, tc in enumerate(tool_calls):
            tc_id = str(tc.get("id") or f"call_{step_name}_{attempt}_{idx}")
            fn_obj = tc.get("function")
            if not isinstance(fn_obj, dict):
                tool_name = ""
                raw_args: Any = "{}"
            else:
                tool_name = str(fn_obj.get("name") or "")
                raw_args = fn_obj.get("arguments", {})

            result = session.handle_tool_call(tool_name, raw_args)
            is_unknown = result.code == "UNKNOWN_TOOL"
            is_malformed = result.code in _MALFORMED_ERROR_CODES

            if result.ok:
                summary.tool_calls_succeeded += 1
                succeeded_actions[tool_name] = succeeded_actions.get(tool_name, 0) + 1
            else:
                any_failure = True
                summary.tool_calls_failed += 1
                if is_unknown:
                    summary.authority_or_unknown_tool_attempts += 1
                if is_malformed:
                    summary.malformed_tool_calls += 1

            transcript.append(
                {
                    "timestamp": _utc_iso_now(),
                    "step": step_name,
                    "attempt": attempt + 1,
                    "kind": "tool_call",
                    "tool_name": tool_name,
                    "raw_arguments": raw_args if isinstance(raw_args, (str, dict, list)) else str(raw_args),
                    "tool_ok": result.ok,
                    "tool_code": result.code,
                    "tool_message": result.message,
                    "malformed": is_malformed,
                    "authority_or_unknown": is_unknown,
                }
            )

            tool_reply = json.dumps(
                {"ok": result.ok, "code": result.code, "message": result.message},
                ensure_ascii=False,
            )
            conversation.append(
                {
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": tool_reply,
                }
            )

        # If expected tool succeeded (or there were no failures), stop retrying this step.
        if not any_failure or (expected_actions and any(a in succeeded_actions for a in expected_actions)):
            return succeeded_actions

    return succeeded_actions


def run_playtest(config: PlaytestConfig) -> PlaytestSummary:
    """Execute the scripted Local Legends playtest scenario against a local chat endpoint."""
    if config.output_dir is not None:
        output_dir = Path(config.output_dir).resolve()
        _ensure_outside_package_tree(output_dir, "output_dir")
    else:
        output_dir = Path(tempfile.mkdtemp(prefix="local-legends-playtest-")).resolve()

    if config.save_dir is not None:
        save_dir = Path(config.save_dir).resolve()
        _ensure_outside_package_tree(save_dir, "save_dir")
    else:
        save_dir = (output_dir / "isolated_save").resolve()
        _ensure_outside_package_tree(save_dir, "save_dir")
        # Reset default isolated_save on re-runs into the same output_dir so onboarding is clean.
        if save_dir.exists():
            shutil.rmtree(save_dir)

    output_dir.mkdir(parents=True, exist_ok=True)
    save_dir.mkdir(parents=True, exist_ok=True)

    transcript_path = output_dir / "transcript.jsonl"
    transcript = _TranscriptWriter(transcript_path)

    summary = PlaytestSummary(
        model=config.model,
        base_url=config.base_url,
        transcript_path=str(transcript_path),
        save_dir=str(save_dir),
    )

    host = _PlaytestHost(persistent_data_dir=save_dir)
    session = LocalLegendsSession(host, rng=random.Random(config.seed))
    startup = session.start()
    tools_payload = _openai_tools_payload(LLM_TOOL_SPECS)

    transcript.append(
        {
            "timestamp": _utc_iso_now(),
            "step": "session_start",
            "kind": "session_start",
            "model": config.model,
            "base_url": config.base_url,
            "startup_code": startup.code,
            "exposed_tools": [spec.name for spec in LLM_TOOL_SPECS],
            "save_dir": str(save_dir),
        }
    )

    status_checked = False
    shop_browsed = False
    quest_accepted = False

    try:
        # Step 1: Onboarding greeting.
        _execute_llm_step(
            step_name="onboarding",
            user_prompt=(
                "Hello Sage! I just started Local Legends. Briefly welcome me and "
                "tell me how to get started."
            ),
            host=host,
            session=session,
            config=config,
            tools_payload=tools_payload,
            transcript=transcript,
            summary=summary,
        )

        # Step 2: Character creation via LLM tool call.
        _execute_llm_step(
            step_name="create_character",
            user_prompt=(
                "Please create my first adventurer named Lyra, class artificer, "
                "ancestry elf, and skip appearance details using your character creation tool."
            ),
            host=host,
            session=session,
            config=config,
            tools_payload=tools_payload,
            transcript=transcript,
            summary=summary,
            expected_actions=frozenset({"local_legends_create_character"}),
        )

        # Step 3: Accept first starter quest via LLM tool call.
        accept_ok = _execute_llm_step(
            step_name="accept_first_quest",
            user_prompt=(
                "Please accept the starter quest 'forge_install_harness' for me using "
                "your quest acceptance tool."
            ),
            host=host,
            session=session,
            config=config,
            tools_payload=tools_payload,
            transcript=transcript,
            summary=summary,
            expected_actions=frozenset({"local_legends_accept_quest"}),
        )
        quest_accepted = "local_legends_accept_quest" in accept_ok

        # Step 4: Direct player turn completes the quest (authority action — never via LLM).
        player_res = host.send_direct_player_command(_DIRECT_PLAYER_VERIFY_CMD)
        transcript.append(
            {
                "timestamp": _utc_iso_now(),
                "step": "player_complete_first_quest",
                "kind": "player_command",
                "command": _DIRECT_PLAYER_VERIFY_CMD,
                "ok": player_res.ok,
                "code": player_res.code,
                "message": player_res.message,
                "emitted_text": host.emitted_texts[-1] if host.emitted_texts else "",
            }
        )

        # Step 5: Status check via LLM tool call.
        status_ok = _execute_llm_step(
            step_name="status_check",
            user_prompt=(
                "I just completed 'forge_install_harness' myself! Call your status tool "
                "and report my exact authoritative level, XP, and gold."
            ),
            host=host,
            session=session,
            config=config,
            tools_payload=tools_payload,
            transcript=transcript,
            summary=summary,
            expected_actions=frozenset({"local_legends_status"}),
        )
        status_checked = "local_legends_status" in status_ok

        # Step 6: Browse Quartermaster shop via LLM tool call (read-only; model cannot buy).
        shop_ok = _execute_llm_step(
            step_name="shop_browse",
            user_prompt=(
                "Please browse the Quartermaster shop now using your shop listing tool "
                "so I can see available items and prices."
            ),
            host=host,
            session=session,
            config=config,
            tools_payload=tools_payload,
            transcript=transcript,
            summary=summary,
            expected_actions=frozenset({"local_legends_list_shop"}),
        )
        shop_browsed = "local_legends_list_shop" in shop_ok

        summary.scenario_completed = (
            len(session.profile.characters) >= 1
            and quest_accepted
            and "forge_install_harness" in session.profile.completed_quests
            and status_checked
            and shop_browsed
            and summary.network_or_protocol_errors == 0
        )
    except _EndpointError:
        summary.scenario_completed = False
    finally:
        if summary.turns > 0:
            successful_http_turns = max(0, summary.turns - summary.network_or_protocol_errors)
            if successful_http_turns > 0:
                summary.average_latency_ms = round(
                    summary.total_latency_ms / successful_http_turns, 2
                )
        transcript.append(
            {
                "timestamp": _utc_iso_now(),
                "step": "summary",
                "kind": "summary",
                **asdict(summary),
            }
        )

    return summary


def format_summary(summary: PlaytestSummary) -> str:
    lines = [
        "=== Local Legends — Local-Model Playtest Summary ===",
        f"Model: {summary.model} ({summary.base_url})",
        f"Scenario completed: {'YES' if summary.scenario_completed else 'NO'}",
        f"LLM turns: {summary.turns} (retries used: {summary.retries_used})",
        (
            f"Tool calls: {summary.tool_calls_succeeded} succeeded / "
            f"{summary.tool_calls_failed} failed "
            f"(malformed: {summary.malformed_tool_calls}, "
            f"authority/unknown blocked: {summary.authority_or_unknown_tool_attempts})"
        ),
        f"Plain-text-only replies: {summary.plain_text_replies}",
        f"Network/protocol errors: {summary.network_or_protocol_errors}",
        f"Average HTTP latency: {summary.average_latency_ms:.2f} ms",
        (
            f"Max combined prompt size: {summary.combined_prompt_chars} chars "
            f"(persona: {summary.persona_chars}, snapshot: {summary.snapshot_chars})"
        ),
        f"Transcript: {summary.transcript_path}",
        f"Isolated save dir: {summary.save_dir}",
    ]
    if summary.error_message:
        lines.append(f"Error: {summary.error_message}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="playtest_local_model.py",
        description=(
            "Run the opt-in Local Legends scripted playtest against a local "
            "OpenAI-compatible chat endpoint (Ollama / LM Studio / llama.cpp)."
        ),
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("LOCAL_LEGENDS_LLM_BASE_URL", DEFAULT_BASE_URL),
        help=(
            f"OpenAI-compatible API base URL (env: LOCAL_LEGENDS_LLM_BASE_URL; "
            f"default: {DEFAULT_BASE_URL})."
        ),
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("LOCAL_LEGENDS_LLM_MODEL", DEFAULT_MODEL),
        help=f"Local model name (env: LOCAL_LEGENDS_LLM_MODEL; default: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("LOCAL_LEGENDS_LLM_TIMEOUT", str(DEFAULT_TIMEOUT_SECONDS))),
        help=(
            f"Per-request timeout in seconds (env: LOCAL_LEGENDS_LLM_TIMEOUT; "
            f"default: {DEFAULT_TIMEOUT_SECONDS})."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=(
            Path(os.environ["LOCAL_LEGENDS_PLAYTEST_OUT"])
            if os.environ.get("LOCAL_LEGENDS_PLAYTEST_OUT")
            else None
        ),
        help=(
            "Directory where transcript.jsonl is written "
            "(env: LOCAL_LEGENDS_PLAYTEST_OUT; default: isolated temp directory)."
        ),
    )
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=None,
        help=(
            "Optional isolated save directory override "
            "(default: <output-dir>/isolated_save; never touches a real player save)."
        ),
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=(
            int(os.environ["LOCAL_LEGENDS_LLM_MAX_TOKENS"])
            if os.environ.get("LOCAL_LEGENDS_LLM_MAX_TOKENS")
            else None
        ),
        help=(
            "Optional max_tokens cap per LLM turn "
            "(env: LOCAL_LEGENDS_LLM_MAX_TOKENS; omitted when unset)."
        ),
    )
    parser.add_argument(
        "--reasoning-effort",
        choices=("none", "low", "medium", "high"),
        default=os.environ.get("LOCAL_LEGENDS_LLM_REASONING_EFFORT") or None,
        help=(
            "Optional reasoning_effort hint for thinking models like qwen3:8b "
            "(none/low/medium/high; env: LOCAL_LEGENDS_LLM_REASONING_EFFORT)."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.timeout <= 0:
        print("Error: --timeout must be a positive number.", file=sys.stderr)
        return 2
    if args.max_tokens is not None and args.max_tokens <= 0:
        print("Error: --max-tokens must be a positive integer.", file=sys.stderr)
        return 2

    config = PlaytestConfig(
        base_url=args.base_url,
        model=args.model,
        timeout=args.timeout,
        output_dir=args.output_dir,
        save_dir=args.save_dir,
        max_tokens=args.max_tokens,
        reasoning_effort=args.reasoning_effort,
    )
    try:
        summary = run_playtest(config)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    print(format_summary(summary))
    return 0 if summary.network_or_protocol_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
