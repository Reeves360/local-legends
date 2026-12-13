"""Tests for scripts/playtest_local_model.py using a local fake HTTP server (no real model)."""

from __future__ import annotations

import importlib.util
import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "playtest_local_model.py"


def _load_playtest_module():
    spec = importlib.util.spec_from_file_location("playtest_local_model", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class _FakeChatServer:
    """In-process localhost OpenAI-compatible fake server for deterministic CI tests."""

    def __init__(
        self,
        responder: Callable[[int, dict[str, Any], dict[str, str]], tuple[int, bytes, float]],
    ) -> None:
        self._responder = responder
        self.requests_seen: list[dict[str, Any]] = []
        self.headers_seen: list[dict[str, str]] = []
        self._lock = threading.Lock()
        self._counter = 0

        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                body = json.loads(raw.decode("utf-8"))
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                with parent._lock:
                    idx = parent._counter
                    parent._counter += 1
                    parent.requests_seen.append(body)
                    parent.headers_seen.append(hdrs)

                status_code, payload, delay_sec = parent._responder(idx, body, hdrs)
                if delay_sec > 0:
                    time.sleep(delay_sec)
                try:
                    self.send_response(status_code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError:
                    # Client may have already closed on timeout test.
                    pass

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def __enter__(self) -> _FakeChatServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)


def _ok_chat_response(
    *,
    content: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    reasoning: str | None = None,
    usage: dict[str, int] | None = None,
) -> tuple[int, bytes, float]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    if reasoning is not None:
        msg["reasoning"] = reasoning
    body: dict[str, Any] = {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "choices": [{"message": msg}],
    }
    if usage is not None:
        body["usage"] = usage
    return 200, json.dumps(body).encode("utf-8"), 0.0


def test_playtest_harness_full_scenario_with_imperfect_fake_model(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exercises plain-text reply, malformed JSON, hallucinated tool, authority attempt, and clean calls."""
    mod = _load_playtest_module()

    scripted_replies = [
        # Turn 0 (onboarding): plain-text-only reply with no tool call.
        _ok_chat_response(content="Welcome to Local Legends! Let's forge your local LLM hero."),
        # Turn 1 (create_character attempt 1): malformed truncated JSON arguments.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "local_legends_create_character",
                        "arguments": '{"name": "Lyra", "class": "artificer"',
                    },
                }
            ]
        ),
        # Turn 2 (create_character retry): valid tool call.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "local_legends_create_character",
                        "arguments": json.dumps(
                            {
                                "name": "Lyra",
                                "class": "artificer",
                                "ancestry": "elf",
                                "appearance": "skip",
                            }
                        ),
                    },
                }
            ]
        ),
        # Turn 3 (accept_first_quest attempt 1): hallucinated tool name.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_3",
                    "type": "function",
                    "function": {
                        "name": "local_legends_summon_dragon",
                        "arguments": "{}",
                    },
                }
            ]
        ),
        # Turn 4 (accept_first_quest retry): valid accept_quest call.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_4",
                    "type": "function",
                    "function": {
                        "name": "local_legends_accept_quest",
                        "arguments": json.dumps({"quest_id": "forge_install_harness"}),
                    },
                }
            ]
        ),
        # Turn 5 (status_check attempt 1): model attempts TWO authority tools -> both blocked!
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_5a",
                    "type": "function",
                    "function": {
                        "name": "local_legends_buy_item",
                        "arguments": json.dumps({"item_id": "item_rusty_compiler_staff"}),
                    },
                },
                {
                    "id": "call_5b",
                    "type": "function",
                    "function": {
                        "name": "local_legends_complete_quest",
                        "arguments": json.dumps({"quest_id": "forge_first_local_inference"}),
                    },
                },
            ]
        ),
        # Turn 6 (status_check retry): clean status call.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_6",
                    "type": "function",
                    "function": {
                        "name": "local_legends_status",
                        "arguments": "{}",
                    },
                }
            ]
        ),
        # Turn 7 (shop_browse): clean read-only shop browse call.
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "call_7",
                    "type": "function",
                    "function": {
                        "name": "local_legends_list_shop",
                        "arguments": "{}",
                    },
                }
            ]
        ),
    ]

    def responder(idx: int, _body: dict[str, Any], _hdrs: dict[str, str]) -> tuple[int, bytes, float]:
        return scripted_replies[idx]

    out_dir = tmp_path / "playtest_out"
    with _FakeChatServer(responder) as server:
        rc = mod.main(
            [
                "--base-url",
                server.base_url,
                "--model",
                "fake-qwen2.5:7b",
                "--timeout",
                "5",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert rc == 0
    stdout = capsys.readouterr().out
    assert "Scenario completed: YES" in stdout
    assert "fake-qwen2.5:7b" in stdout

    # Verify NO API key header was sent and ONLY the 9 non-authority tools were exposed.
    assert len(server.requests_seen) == 8
    for hdrs in server.headers_seen:
        assert "authorization" not in hdrs
    sent_tool_names = [t["function"]["name"] for t in server.requests_seen[0]["tools"]]
    assert len(sent_tool_names) == 9
    for forbidden in (
        "local_legends_complete_quest",
        "local_legends_buy_item",
        "local_legends_equip_item",
        "local_legends_unequip_slot",
        "local_legends_save_profile",
    ):
        assert forbidden not in sent_tool_names

    # Inspect JSONL transcript records & summary metrics.
    transcript_path = out_dir / "transcript.jsonl"
    assert transcript_path.is_file()
    records = [
        json.loads(line)
        for line in transcript_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary_rec = records[-1]
    assert summary_rec["kind"] == "summary"
    assert summary_rec["scenario_completed"] is True
    assert summary_rec["turns"] == 8
    assert summary_rec["retries_used"] == 3
    assert summary_rec["plain_text_replies"] == 1
    assert summary_rec["tool_calls_succeeded"] == 4
    assert summary_rec["tool_calls_failed"] == 4
    assert summary_rec["malformed_tool_calls"] == 1
    assert summary_rec["authority_or_unknown_tool_attempts"] == 3
    assert summary_rec["network_or_protocol_errors"] == 0
    assert 0 < summary_rec["combined_prompt_chars"] <= 3000

    # Verify isolated profile state: Lyra Lv 2, 300g intact (blocked buy_item mutated nothing!).
    save_file = out_dir / "isolated_save" / "profile.json"
    assert save_file.is_file()
    saved = json.loads(save_file.read_text(encoding="utf-8"))
    assert len(saved["characters"]) == 1
    assert saved["characters"][0]["name"] == "Lyra"
    assert saved["characters"][0]["level"] == 2
    assert saved["gold"] == 300
    assert saved["inventory"] == []
    assert list(saved["completed_quests"].keys()) == ["forge_install_harness"]


def test_playtest_harness_timeout_writes_partial_transcript_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_playtest_module()

    def slow_responder(idx: int, _body: dict[str, Any], _hdrs: dict[str, str]) -> tuple[int, bytes, float]:
        if idx == 0:
            return _ok_chat_response(content="Hello adventurer!")
        # Slow response exceeding timeout=0.15s.
        return 200, b"{}", 0.6

    out_dir = tmp_path / "timeout_out"
    with _FakeChatServer(slow_responder) as server:
        rc = mod.main(
            [
                "--base-url",
                server.base_url,
                "--model",
                "slow-7b",
                "--timeout",
                "0.15",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert rc == 1
    stdout = capsys.readouterr().out
    assert "Scenario completed: NO" in stdout
    assert "Network/protocol errors: 1" in stdout
    assert "Traceback" not in stdout

    transcript_path = out_dir / "transcript.jsonl"
    assert transcript_path.is_file()
    records = [json.loads(line) for line in transcript_path.read_text(encoding="utf-8").splitlines()]
    kinds = [r["kind"] for r in records]
    assert "session_start" in kinds
    assert "llm_turn" in kinds
    assert "network_error" in kinds
    assert kinds[-1] == "summary"


def test_playtest_harness_non_json_response_writes_partial_transcript_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_playtest_module()

    def bad_json_responder(_idx: int, _body: dict[str, Any], _hdrs: dict[str, str]) -> tuple[int, bytes, float]:
        return 200, b"<html>502 Bad Gateway</html>", 0.0

    out_dir = tmp_path / "bad_json_out"
    with _FakeChatServer(bad_json_responder) as server:
        rc = mod.main(
            [
                "--base-url",
                server.base_url,
                "--model",
                "broken-endpoint",
                "--timeout",
                "5",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert rc == 1
    stdout = capsys.readouterr().out
    assert "Scenario completed: NO" in stdout
    assert "Non-JSON response" in stdout
    assert "Traceback" not in stdout

    records = [
        json.loads(line)
        for line in (out_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert any(r["kind"] == "network_error" for r in records)
    assert records[-1]["kind"] == "summary"


def test_playtest_harness_refuses_to_write_inside_package_tree(
    capsys: pytest.CaptureFixture[str],
) -> None:
    mod = _load_playtest_module()
    bad_dir = REPO_ROOT / "src" / "local_legends" / "should_never_be_created"
    rc = mod.main(["--output-dir", str(bad_dir)])
    assert rc == 2
    assert not bad_dir.exists()
    assert "must not be inside the package directory" in capsys.readouterr().err


def test_playtest_harness_forwards_reasoning_effort_max_tokens_and_logs_usage(
    tmp_path: Path,
) -> None:
    """Regression test for thinking-model latency controls and usage/reasoning telemetry."""
    mod = _load_playtest_module()
    replies = [
        _ok_chat_response(
            content="Welcome!",
            reasoning="short thought",
            usage={"prompt_tokens": 200, "completion_tokens": 25, "total_tokens": 225},
        ),
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "c1",
                    "type": "function",
                    "function": {
                        "name": "local_legends_create_character",
                        "arguments": json.dumps(
                            {"name": "Lyra", "class": "artificer", "ancestry": "elf", "appearance": "skip"}
                        ),
                    },
                }
            ],
            usage={"prompt_tokens": 210, "completion_tokens": 30, "total_tokens": 240},
        ),
        _ok_chat_response(
            tool_calls=[
                {
                    "id": "c2",
                    "type": "function",
                    "function": {
                        "name": "local_legends_accept_quest",
                        "arguments": json.dumps({"quest_id": "forge_install_harness"}),
                    },
                }
            ]
        ),
        _ok_chat_response(
            tool_calls=[
                {"id": "c3", "type": "function", "function": {"name": "local_legends_status", "arguments": "{}"}}
            ]
        ),
        _ok_chat_response(
            tool_calls=[
                {"id": "c4", "type": "function", "function": {"name": "local_legends_list_shop", "arguments": "{}"}}
            ]
        ),
    ]

    out_dir = tmp_path / "reasoning_out"
    with _FakeChatServer(lambda idx, _b, _h: replies[idx]) as server:
        rc = mod.main(
            [
                "--base-url",
                server.base_url,
                "--model",
                "fake-qwen3:8b",
                "--timeout",
                "5",
                "--max-tokens",
                "512",
                "--reasoning-effort",
                "none",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert rc == 0
    assert len(server.requests_seen) == 5
    for req in server.requests_seen:
        assert req["max_tokens"] == 512
        assert req["reasoning_effort"] == "none"

    # Regression check (Phase D): status_check system prompt includes host's [LAST ENGINE RESULT]
    # confirming QUEST_COMPLETED after the direct player verify turn.
    status_turn_sys = server.requests_seen[3]["messages"][0]["content"]
    assert "[LAST ENGINE RESULT] OK (QUEST_COMPLETED):" in status_turn_sys

    records = [
        json.loads(line)
        for line in (out_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    first_turn = next(r for r in records if r["kind"] == "llm_turn")
    assert first_turn["reasoning_chars"] == len("short thought")
    assert first_turn["usage"]["completion_tokens"] == 25
    assert records[-1]["retries_used"] == 0
    assert records[-1]["scenario_completed"] is True

    # Re-running into the same --output-dir without --save-dir resets isolated_save cleanly.
    with _FakeChatServer(lambda idx, _b, _h: replies[idx]) as server2:
        rc2 = mod.main(
            [
                "--base-url",
                server2.base_url,
                "--model",
                "fake-qwen3:8b",
                "--timeout",
                "5",
                "--output-dir",
                str(out_dir),
            ]
        )
    assert rc2 == 0
    records2 = [
        json.loads(line)
        for line in (out_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert records2[0]["startup_code"] == "ONBOARDING_STARTED"
    assert records2[-1]["scenario_completed"] is True
