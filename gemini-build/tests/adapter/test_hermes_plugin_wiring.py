"""Fake-ctx tests for Milestone 9 Phase B real Hermes 1.0.2 plugin wiring."""

from __future__ import annotations

import ast
import importlib.util
import json
import random
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import local_legends
from local_legends.hermes_adapter import plugin as hermes_plugin
from local_legends.hermes_adapter.contract import HostAdapter
from local_legends.hermes_adapter.session import MAX_NARRATION_CHARS
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXED_NOW = datetime(2026, 12, 14, 18, 0, 0, tzinfo=timezone.utc)

FORBIDDEN_TOOL_SUBSTRINGS = (
    "complete_quest",
    "buy_item",
    "equip_item",
    "unequip_slot",
    "save_profile",
    "load_profile",
    "recover_backup",
)


def _fixed_clock() -> datetime:
    return FIXED_NOW


class FakeHermesCtx:
    """Minimal recording stub matching Hermes 1.0.2 PluginContext method signatures."""

    def __init__(self) -> None:
        self.commands: dict[str, dict[str, Any]] = {}
        self.tools: list[dict[str, Any]] = []
        self.prompt_sections: list[dict[str, Any]] = []
        self.hooks: list[dict[str, Any]] = []
        self.unload_callbacks: list[Any] = []

    def register_command(
        self,
        name: str,
        handler: Any,
        description: str = "",
        args_hint: str = "",
        argument_mode: str | None = None,
        busy_policy: str | None = None,
    ) -> str:
        self.commands[name] = {
            "handler": handler,
            "description": description,
            "args_hint": args_hint,
            "argument_mode": argument_mode,
            "busy_policy": busy_policy,
        }
        return f"cmd:{name}"

    def register_tool(
        self,
        name: str,
        toolset: str,
        schema: dict[str, Any],
        handler: Any,
        check_fn: Any = None,
        requires_env: list[Any] | None = None,
        is_async: bool = False,
        description: str = "",
        emoji: str = "",
        override: bool = False,
        default_platforms: tuple[str, ...] | list[str] = (),
    ) -> str:
        self.tools.append(
            {
                "name": name,
                "toolset": toolset,
                "schema": schema,
                "handler": handler,
                "check_fn": check_fn,
                "requires_env": requires_env,
                "is_async": is_async,
                "description": description,
                "emoji": emoji,
                "override": override,
                "default_platforms": default_platforms,
            }
        )
        return f"tool:{name}"

    def register_system_prompt_section(
        self,
        id: str,
        content: Any,
        *,
        position: str = "after_memory",
        max_chars: int = 4000,
    ) -> str:
        self.prompt_sections.append(
            {
                "id": id,
                "content": content,
                "position": position,
                "max_chars": max_chars,
            }
        )
        return f"section:{id}"

    def register_hook(
        self,
        hook_name: str,
        callback: Any,
        *,
        hold_stream: bool = False,
    ) -> str:
        self.hooks.append(
            {
                "hook_name": hook_name,
                "callback": callback,
                "hold_stream": hold_stream,
            }
        )
        return f"hook:{hook_name}"

    def on_unload(self, callback: Any) -> str:
        self.unload_callbacks.append(callback)
        return "unload"


def _parse_simple_plugin_yaml(path: Path) -> dict[str, Any]:
    """Stdlib-only parser for our flat/list plugin.yaml (keeps tests zero-dependency)."""
    data: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            assert current_list_key is not None, f"Unexpected list item: {line}"
            data[current_list_key].append(line[2:].strip().strip('"').strip("'"))
            continue
        key, _, raw_val = line.partition(":")
        key = key.strip()
        val = raw_val.strip()
        if not val:
            data[key] = []
            current_list_key = key
        else:
            current_list_key = None
            if val.startswith('"') and val.endswith('"'):
                data[key] = val[1:-1]
            elif val.startswith("'") and val.endswith("'"):
                data[key] = val[1:-1]
            elif val.isdigit():
                data[key] = int(val)
            else:
                data[key] = val
    return data


def test_register_captures_exact_command_9_tools_hooks_prompt_and_manifest_parity(
    tmp_path: Path,
) -> None:
    ctx = FakeHermesCtx()
    runtime = hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: tmp_path / "save",
        clock=_fixed_clock,
        rng=random.Random(7),
    )

    assert isinstance(hermes_plugin.HermesHostAdapter(), HostAdapter)

    # 1. Exact command name: "legends" (no leading slash per Hermes register_command contract).
    assert list(ctx.commands.keys()) == ["legends"]
    assert ctx.commands["legends"]["argument_mode"] == "mixed"

    # 2. Exact 9 LLM tools, toolset "local_legends", zero authority/persistence tools.
    expected_tool_names = [spec.name for spec in LLM_TOOL_SPECS]
    registered_tool_names = [t["name"] for t in ctx.tools]
    assert len(registered_tool_names) == 9
    assert registered_tool_names == expected_tool_names

    for tool_entry in ctx.tools:
        assert tool_entry["toolset"] == "local_legends"
        assert tool_entry["override"] is False
        assert tool_entry["is_async"] is False
        schema = tool_entry["schema"]
        assert schema["name"] == tool_entry["name"]
        assert schema["parameters"]["additionalProperties"] is False
        for forbidden in FORBIDDEN_TOOL_SUBSTRINGS:
            assert forbidden not in tool_entry["name"]

    # 3. Static Sage persona section within Hermes's 4,000-char cap.
    assert len(ctx.prompt_sections) == 1
    sec = ctx.prompt_sections[0]
    assert sec["id"] == "local-legends.sage-persona"
    assert sec["position"] == "after_memory"
    assert 0 < sec["max_chars"] <= 4000
    assert isinstance(sec["content"], str)
    assert len(sec["content"]) <= sec["max_chars"]
    assert "Sage" in sec["content"]

    # 4. Exact hooks: pre_llm_call (hold_stream=False) and transform_llm_output (hold_stream=True).
    hooks_by_name = {h["hook_name"]: h for h in ctx.hooks}
    assert list(hooks_by_name.keys()) == ["pre_llm_call", "transform_llm_output"]
    assert hooks_by_name["pre_llm_call"]["hold_stream"] is False
    assert hooks_by_name["transform_llm_output"]["hold_stream"] is True

    # 5. Unload callback registered.
    assert len(ctx.unload_callbacks) == 1
    assert ctx.unload_callbacks[0] == runtime.unload

    # 6. plugin.yaml matches registrations and package metadata 1:1.
    manifest = _parse_simple_plugin_yaml(REPO_ROOT / "plugin.yaml")
    assert manifest["manifest_version"] == 2
    assert manifest["name"] == "local-legends"
    assert manifest["kind"] == "standalone"
    assert manifest["version"] == local_legends.__version__
    assert "The computer is your dungeon." in manifest["description"]
    assert manifest["license"] == "MIT"
    assert manifest["provides_tools"] == registered_tool_names
    assert manifest["provides_hooks"] == list(hooks_by_name.keys())

    # 7. pyproject.toml entry point matches Hermes's hermes_agent.plugins group.
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ep = pyproject["project"]["entry-points"]["hermes_agent.plugins"]
    assert ep["local-legends"] == "local_legends.hermes_adapter.plugin:register"


def test_root_init_entry_point_delegates_to_register(tmp_path: Path) -> None:
    root_init = REPO_ROOT / "__init__.py"
    assert root_init.is_file()

    spec = importlib.util.spec_from_file_location("local_legends_root_plugin_test", root_init)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    ctx = FakeHermesCtx()
    module.register(ctx)
    assert list(ctx.commands.keys()) == ["legends"]
    assert len(ctx.tools) == 9
    assert [h["hook_name"] for h in ctx.hooks] == ["pre_llm_call", "transform_llm_output"]


def test_command_handler_returns_str_never_prints_and_catches_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ctx = FakeHermesCtx()
    save_dir = tmp_path / "cmd_save"
    hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: save_dir,
        clock=_fixed_clock,
        rng=random.Random(10),
    )
    cmd_handler = ctx.commands["legends"]["handler"]

    # Bare /legends -> help output, no stdout/stderr printing.
    bare_out = cmd_handler("")
    assert isinstance(bare_out, str)
    assert "=== Local Legends Commands (/legends) ===" in bare_out

    # Create character + verify quest directly as player (authority allowed).
    create_out = cmd_handler("create --name Kael --class artificer --ancestry elf")
    assert "Kael" in create_out
    assert (save_dir / "profile.json").is_file()

    verify_out = cmd_handler(
        'verify forge_install_harness harness_or_tool=ollama output_snippet="ollama version 0.5.7"'
    )
    assert "[Engine] +100 XP | +300g" in verify_out

    buy_out = cmd_handler("buy item_rusty_compiler_staff")
    assert "Bought Rusty Compiler Staff" in buy_out

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    # Exception safety: broken resolver must never propagate out of command handler.
    ctx_err = FakeHermesCtx()

    def _boom() -> Path:
        raise RuntimeError("disk offline")

    hermes_plugin.register(ctx_err, save_dir_resolver=_boom)
    safe_reply = ctx_err.commands["legends"]["handler"]("status")
    assert isinstance(safe_reply, str)
    assert "/legends help" in safe_reply


def test_tool_handlers_return_json_enforce_llm_origin_and_attach_turn_footer(
    tmp_path: Path,
) -> None:
    ctx = FakeHermesCtx()
    save_dir = tmp_path / "tool_save"
    hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: save_dir,
        clock=_fixed_clock,
        rng=random.Random(21),
    )
    tools_by_name = {t["name"]: t["handler"] for t in ctx.tools}
    hooks_by_name = {h["hook_name"]: h["callback"] for h in ctx.hooks}

    # 1. pre_llm_call returns dynamic snapshot context.
    pre_ctx = hooks_by_name["pre_llm_call"](turn_id="turn-1")
    assert isinstance(pre_ctx, dict)
    assert "context" in pre_ctx
    assert "ONBOARDING" in pre_ctx["context"]

    # 2. Non-game turn: no Local Legends tool ran -> transform_llm_output returns None!
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Just chatting about Python.", turn_id="turn-non-game"
        )
        is None
    )
    assert (
        hooks_by_name["transform_llm_output"](response_text="No turn id.", turn_id="")
        is None
    )

    # 3. LLM creates character via tool call -> JSON string returned, turn footer attached.
    raw_json = tools_by_name["local_legends_create_character"](
        {"name": "Sera", "class": "scholar", "ancestry": "gnome"},
        turn_id="turn-create",
    )
    parsed = json.loads(raw_json)
    assert parsed["ok"] is True
    assert parsed["code"] == "CHARACTER_ADDED"
    assert "[Engine]" in parsed["engine_footer"]

    rewritten = hooks_by_name["transform_llm_output"](
        response_text="Welcome to the Forge, Sera!",
        turn_id="turn-create",
    )
    assert rewritten is not None
    assert "Welcome to the Forge, Sera!" in rewritten
    assert "[Engine]" in rewritten

    # Subsequent call for same turn_id is a no-op (consumed once).
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Already done.", turn_id="turn-create"
        )
        is None
    )

    # 4. Empty or oversized LLM narration falls back cleanly on a game turn.
    tools_by_name["local_legends_status"]({}, turn_id="turn-empty")
    fallback_empty = hooks_by_name["transform_llm_output"](
        response_text="   ", turn_id="turn-empty"
    )
    assert fallback_empty is not None
    assert "Active: Sera" in fallback_empty

    tools_by_name["local_legends_status"]({}, turn_id="turn-oversized")
    fallback_big = hooks_by_name["transform_llm_output"](
        response_text="x" * (MAX_NARRATION_CHARS + 50),
        turn_id="turn-oversized",
    )
    assert fallback_big is not None
    assert len(fallback_big) < MAX_NARRATION_CHARS
    assert "Active: Sera" in fallback_big

    # 5. Forbidden field injection rejected cleanly via JSON response.
    bad_json = tools_by_name["local_legends_status"](
        {"xp": 9999, "gold": 9999}, turn_id="turn-bad"
    )
    bad_parsed = json.loads(bad_json)
    assert bad_parsed["ok"] is False

    # 6. Direct player command notice propagates once into next pre_llm_call context.
    ctx.commands["legends"]["handler"](
        'verify forge_install_harness harness_or_tool=ollama output_snippet="ollama 0.5.7"'
    )
    next_ctx = hooks_by_name["pre_llm_call"](turn_id="turn-after-cmd")
    assert next_ctx is not None
    assert "[LAST ENGINE RESULT] OK (QUEST_COMPLETED)" in next_ctx["context"]
    following_ctx = hooks_by_name["pre_llm_call"](turn_id="turn-following")
    assert following_ctx is not None
    assert "[LAST ENGINE RESULT]" not in following_ctx["context"]


def test_save_dir_resolved_per_operation_never_cached_across_profile_switches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile_a = tmp_path / "profile_a"
    profile_b = tmp_path / "profile_b"
    active_dir = {"path": profile_a}

    ctx = FakeHermesCtx()
    runtime = hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: active_dir["path"],
        clock=_fixed_clock,
        rng=random.Random(30),
    )
    cmd = ctx.commands["legends"]["handler"]

    cmd("create --name Alice --class bard --ancestry human")
    assert (profile_a / "profile.json").is_file()
    assert not (profile_b / "profile.json").exists()

    # Simulate Hermes switching to a different profile mid-process.
    active_dir["path"] = profile_b
    status_b = cmd("status")
    assert "Alice" not in status_b
    cmd("create --name Bob --class sentinel --ancestry dwarf")
    assert (profile_b / "profile.json").is_file()

    # Switch back to profile A: Alice is still intact and isolated from Bob.
    active_dir["path"] = profile_a
    status_a = cmd("status")
    assert "Active: Alice" in status_a
    assert "Bob" not in status_a

    # LOCAL_LEGENDS_SAVE_DIR override wins over plugin_data_dir in resolve_hermes_save_dir().
    override_dir = tmp_path / "env_override"
    monkeypatch.setenv("LOCAL_LEGENDS_SAVE_DIR", str(override_dir))
    assert hermes_plugin.resolve_hermes_save_dir() == override_dir

    # Unload clears all cached sessions cleanly.
    ctx.unload_callbacks[0]()
    assert runtime._sessions == {}
    assert runtime._turn_outcomes == {}
    assert runtime._unloaded is True


def test_hermes_session_id_footer_correlation_consumption_isolation_and_fail_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression tests matching real Hermes 1.0.2 kwargs (no `turn_id` on tool handlers)."""
    now = {"t": 1000.0}
    ctx = FakeHermesCtx()
    save_dir = tmp_path / "hermes_corr_save"
    hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: save_dir,
        clock=_fixed_clock,
        rng=random.Random(42),
        monotonic_fn=lambda: now["t"],
    )
    tools_by_name = {t["name"]: t["handler"] for t in ctx.tools}
    hooks_by_name = {h["hook_name"]: h["callback"] for h in ctx.hooks}

    # 1. Game tool turn with Hermes 1.0.2 tool kwargs (session_id + task_id, NO turn_id):
    #    transform_llm_output receives session_id + turn_id -> appends [Engine] footer.
    hooks_by_name["pre_llm_call"](
        session_id="sess-alpha", task_id="task-1", turn_id="turn-1"
    )
    raw = tools_by_name["local_legends_status"](
        {},
        session_id="sess-alpha",
        task_id="task-1",
        conversation_id="conv-1",
        user_task="Check my status",
    )
    parsed = json.loads(raw)
    assert parsed["ok"] is True

    rewritten = hooks_by_name["transform_llm_output"](
        response_text="Sage checked your ledger.",
        session_id="sess-alpha",
        turn_id="turn-1",
        model="qwen4-35b-a3b:latest",
        platform="cli",
    )
    assert rewritten is not None
    assert rewritten.startswith("Sage checked your ledger.\n\n[Engine] ")

    # 2. Subsequent non-game turn in the SAME session -> NO footer (outcome consumed once).
    hooks_by_name["pre_llm_call"](
        session_id="sess-alpha", task_id="task-2", turn_id="turn-2"
    )
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Paris is the capital of France.",
            session_id="sess-alpha",
            turn_id="turn-2",
            model="qwen4-35b-a3b:latest",
            platform="cli",
        )
        is None
    )

    # 3. Different session isolation: tool runs in sess-alpha, sess-beta sees NO footer.
    hooks_by_name["pre_llm_call"](
        session_id="sess-alpha", task_id="task-3", turn_id="turn-3"
    )
    tools_by_name["local_legends_list_quests"](
        {}, session_id="sess-alpha", task_id="task-3"
    )
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Unrelated reply in another session.",
            session_id="sess-beta",
            turn_id="turn-other",
        )
        is None
    )
    # sess-alpha still gets its own footer intact.
    alpha_rewritten = hooks_by_name["transform_llm_output"](
        response_text="Here are your open quests.",
        session_id="sess-alpha",
        turn_id="turn-3",
    )
    assert alpha_rewritten is not None
    assert "[Engine] QUESTS_LIST:" in alpha_rewritten

    # 4. Stale/aborted turn protection: if a prior game turn never reached transform_llm_output,
    #    both next-turn pre_llm_call clearing AND turn_id mismatch AND TTL expiry prevent leakage.
    hooks_by_name["pre_llm_call"](
        session_id="sess-alpha", task_id="task-4", turn_id="turn-4"
    )
    tools_by_name["local_legends_status"](
        {}, session_id="sess-alpha", task_id="task-4"
    )
    # New turn starts in same session without calling any game tool -> cleared by pre_llm_call.
    hooks_by_name["pre_llm_call"](
        session_id="sess-alpha", task_id="task-5", turn_id="turn-5"
    )
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Normal chat after an aborted game turn.",
            session_id="sess-alpha",
            turn_id="turn-5",
        )
        is None
    )

    # Even if pre_llm_call were skipped, a different turn_id discards the stale outcome.
    hooks_by_name["pre_llm_call"](
        session_id="sess-gamma", task_id="task-6", turn_id="turn-6"
    )
    tools_by_name["local_legends_status"](
        {}, session_id="sess-gamma", task_id="task-6"
    )
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Later turn with different turn_id.",
            session_id="sess-gamma",
            turn_id="turn-7",
        )
        is None
    )

    # TTL expiration prevents an ancient unconsumed outcome from ever firing.
    tools_by_name["local_legends_status"]({}, session_id="sess-ttl", task_id="task-ttl")
    now["t"] += hermes_plugin._TURN_OUTCOME_TTL_SECONDS + 1.0
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Reply much later.",
            session_id="sess-ttl",
            turn_id="turn-ttl",
        )
        is None
    )

    # 5. Fail-open when transform callback encounters an internal exception -> returns None!
    tools_by_name["local_legends_status"](
        {}, session_id="sess-boom", task_id="task-boom"
    )

    def _exploding_footer(*_args: Any, **_kwargs: Any) -> str:
        raise RuntimeError("simulated renderer failure")

    monkeypatch.setattr(hermes_plugin, "render_engine_footer", _exploding_footer)
    assert (
        hooks_by_name["transform_llm_output"](
            response_text="Reply must never be withheld on plugin error.",
            session_id="sess-boom",
            turn_id="turn-boom",
        )
        is None
    )


def test_plugin_wiring_has_no_shell_network_or_monkey_patching() -> None:
    forbidden_modules = {"subprocess", "socket", "urllib", "http", "httpx", "requests", "shutil"}
    files_to_check = [
        REPO_ROOT / "__init__.py",
        REPO_ROOT / "src" / "local_legends" / "hermes_adapter" / "plugin.py",
    ]
    for py_file in files_to_check:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_modules
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").split(".")[0]
                assert mod not in forbidden_modules
