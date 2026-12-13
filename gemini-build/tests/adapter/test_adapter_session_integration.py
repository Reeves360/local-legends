"""Integration tests for LocalLegendsSession through FakeHermesHost."""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_legends.engine.models import ActionResult
from local_legends.hermes_adapter.contract import EventOrigin
from local_legends.hermes_adapter.session import LocalLegendsSession
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS
from tests.adapter.fake_hermes_host import FakeHermesHost

FIXED_NOW = datetime(2026, 12, 11, 14, 0, 0, tzinfo=timezone.utc)
VALID_VERIFY_HARNESS_CMD = (
    '/legends verify forge_install_harness harness_or_tool=ollama '
    'output_snippet="ollama version is 0.5.7"'
)
STARTER_ITEM_ID = "item_rusty_compiler_staff"


def _fixed_clock() -> datetime:
    return FIXED_NOW


def _make_session(
    tmp_path: Path,
    *,
    narrator=None,
    seed: int = 42,
) -> tuple[FakeHermesHost, LocalLegendsSession]:
    save_dir = tmp_path / "external_save"
    host = FakeHermesHost(persistent_data_dir=save_dir)
    session = LocalLegendsSession(
        host,
        clock=_fixed_clock,
        rng=random.Random(seed),
        narrator=narrator,
    )
    return host, session


def test_first_run_onboarding_creates_nothing_on_disk_and_registers_bindings(
    tmp_path: Path,
) -> None:
    host, session = _make_session(tmp_path)
    startup = session.start()

    assert startup.ok is True
    assert startup.code == "ONBOARDING_STARTED"
    assert session.profile.characters == []
    assert not (tmp_path / "external_save" / "profile.json").exists()

    assert "/legends" in host.command_handlers
    assert host.registered_tools == LLM_TOOL_SPECS
    assert host.latest_system_prompt is not None
    assert "ONBOARDING (no adventurer created yet)" in host.latest_system_prompt


def test_full_flow_tool_create_direct_player_quest_and_reload_across_restart(
    tmp_path: Path,
) -> None:
    host, session = _make_session(tmp_path)
    session.start()

    # 1. Create character via exposed LLM tool call.
    create_res = host.invoke_llm_tool(
        session,
        "local_legends_create_character",
        {
            "name": "Lyra",
            "class": "artificer",
            "ancestry": "elf",
            "gender": "female",
            "appearance": "skip",
        },
    )
    assert create_res.ok is True
    assert create_res.code == "CHARACTER_ADDED"
    assert session.last_save_result is not None and session.last_save_result.ok is True

    save_file = tmp_path / "external_save" / "profile.json"
    assert save_file.is_file()

    # 2. Complete a real quest via direct player command (structured_evidence).
    verify_res = host.send_direct_player_command(VALID_VERIFY_HARNESS_CMD)
    assert verify_res.ok is True
    assert verify_res.code == "QUEST_COMPLETED"
    assert verify_res.data["base_xp"] == 100
    assert verify_res.data["gold_awarded"] == 300
    assert host.latest_emitted_text is not None
    assert "[Engine]" in host.latest_emitted_text
    assert "+100 XP" in host.latest_emitted_text
    assert "+300g" in host.latest_emitted_text

    # 3. Buy a 300g common item via direct player command.
    buy_res = host.send_direct_player_command(f"/legends buy {STARTER_ITEM_ID}")
    assert buy_res.ok is True
    assert buy_res.code == "ITEM_PURCHASED"
    assert session.profile.gold == 0

    saved_snapshot = session.profile.to_dict()

    # 4. Simulate full process/host restart with a brand-new host & session instance.
    host2 = FakeHermesHost(persistent_data_dir=tmp_path / "external_save")
    session2 = LocalLegendsSession(host2, clock=_fixed_clock, rng=random.Random(99))
    load_res = session2.start()

    assert load_res.ok is True
    assert load_res.code == "LOADED"
    assert session2.profile.to_dict() == saved_snapshot
    assert len(session2.profile.characters) == 1
    assert session2.profile.characters[0].name == "Lyra"
    assert session2.profile.characters[0].level == 2
    assert "forge_install_harness" in session2.profile.completed_quests
    assert any(e.item_id == STARTER_ITEM_ID for e in session2.profile.inventory)


def test_llm_attempts_to_buy_or_complete_quest_are_rejected_with_no_save_mutation(
    tmp_path: Path,
) -> None:
    host, session = _make_session(tmp_path)
    session.start()

    # Create character + earn 300g via legitimate direct player command.
    host.invoke_llm_tool(
        session,
        "local_legends_create_character",
        {"name": "Bram", "randomize": True},
    )
    res_q1 = host.send_direct_player_command(VALID_VERIFY_HARNESS_CMD)
    assert res_q1.ok is True
    assert session.profile.gold == 300

    save_file = tmp_path / "external_save" / "profile.json"
    bytes_before = save_file.read_bytes()
    state_before = session.profile.to_dict()
    session.last_save_result = None

    # Attempt A: LLM tries unexposed tool names directly.
    for forbidden_tool, payload in [
        ("local_legends_complete_quest", {"quest_id": "forge_first_local_inference"}),
        ("complete_quest", {"quest_id": "forge_first_local_inference"}),
        ("local_legends_buy_item", {"item_id": STARTER_ITEM_ID}),
        ("buy_item", {"item_id": STARTER_ITEM_ID}),
        ("local_legends_equip_item", {"item_id": STARTER_ITEM_ID}),
        ("local_legends_unequip_slot", {"slot": "weapon"}),
        ("local_legends_save_profile", {}),
        ("local_legends_load_profile", {}),
        ("local_legends_recover_backup", {}),
    ]:
        res = host.invoke_llm_tool(session, forbidden_tool, payload)
        assert res.ok is False
        assert res.code == "UNKNOWN_TOOL"

    # Attempt B: LLM tries injecting forbidden fields into an exposed tool.
    res_inject = host.invoke_llm_tool(
        session,
        "local_legends_status",
        {"xp": 99999, "gold": 99999},
    )
    assert res_inject.ok is False

    # Attempt C: LLM tries sending slash commands for authority actions.
    for cmd, expected_code in [
        (
            '/legends confirm-quest forge_first_local_inference --note "I ran it"',
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (
            '/legends verify forge_first_local_inference harness_or_tool=ollama output_snippet="hello"',
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (f"/legends buy {STARTER_ITEM_ID}", "LLM_ACTION_FORBIDDEN"),
        (f"/legends equip {STARTER_ITEM_ID}", "LLM_ACTION_FORBIDDEN"),
        ("/legends unequip weapon", "LLM_ACTION_FORBIDDEN"),
        ("/legends save", "LLM_ACTION_FORBIDDEN"),
    ]:
        res_cmd = host.send_llm_command(cmd)
        assert res_cmd.ok is False
        assert res_cmd.code == expected_code

    # Zero in-memory mutation, zero disk writes.
    assert session.profile.to_dict() == state_before
    assert save_file.read_bytes() == bytes_before
    assert session.last_save_result is None


def test_unknown_origin_authority_and_persistence_attempts_are_denied(
    tmp_path: Path,
) -> None:
    host, session = _make_session(tmp_path)
    session.start()

    host.send_direct_player_command("/legends create --randomize")
    res_q1 = host.send_direct_player_command(VALID_VERIFY_HARNESS_CMD)
    assert res_q1.ok is True

    save_file = tmp_path / "external_save" / "profile.json"
    bytes_before = save_file.read_bytes()
    state_before = session.profile.to_dict()
    session.last_save_result = None

    for cmd, expected_code in [
        (
            '/legends confirm-quest forge_first_local_inference --note "ambiguous origin"',
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (
            '/legends verify forge_first_local_inference harness_or_tool=ollama output_snippet="ok"',
            "LLM_COMPLETION_FORBIDDEN",
        ),
        (f"/legends buy {STARTER_ITEM_ID}", "LLM_ACTION_FORBIDDEN"),
        (f"/legends equip {STARTER_ITEM_ID}", "LLM_ACTION_FORBIDDEN"),
        ("/legends unequip weapon", "LLM_ACTION_FORBIDDEN"),
        ("/legends save", "LLM_ACTION_FORBIDDEN"),
        ("/legends load", "LLM_ACTION_FORBIDDEN"),
        ("/legends recover", "LLM_ACTION_FORBIDDEN"),
    ]:
        res = host.send_unknown_origin_command(cmd)
        assert res.ok is False
        assert res.code == expected_code

    # Also test calling handle_text_command with default origin (no raw_event, no origin arg).
    res_default = session.handle_text_command(f"/legends buy {STARTER_ITEM_ID}")
    assert res_default.ok is False
    assert res_default.code == "LLM_ACTION_FORBIDDEN"

    assert session.profile.to_dict() == state_before
    assert save_file.read_bytes() == bytes_before
    assert session.last_save_result is None


def test_system_probe_requires_system_internal_origin(tmp_path: Path) -> None:
    host, session = _make_session(tmp_path)
    session.start()
    host.send_direct_player_command("/legends create --randomize")

    probe_payload = {
        "passed": True,
        "probe_id": "probe_harness_binary",
        "details": "ollama 0.5.7 detected on PATH",
    }

    # Unknown origin maps to "llm" and must be denied even on handle_system_probe.
    denied = host.send_system_probe(
        session,
        "forge_install_harness",
        probe_payload,
        origin=EventOrigin.UNKNOWN,
    )
    assert denied.ok is False
    assert denied.code == "LLM_COMPLETION_FORBIDDEN"
    assert "forge_install_harness" not in session.profile.completed_quests

    # Genuine SYSTEM_INTERNAL origin succeeds and auto-saves.
    ok_res = host.send_system_probe(
        session,
        "forge_install_harness",
        probe_payload,
        origin=EventOrigin.SYSTEM_INTERNAL,
    )
    assert ok_res.ok is True
    assert ok_res.code == "QUEST_COMPLETED"
    assert "forge_install_harness" in session.profile.completed_quests


def test_narration_and_fallback_composition(tmp_path: Path) -> None:
    # 1. With working narrator: read-only views include narration + deterministic view + [Engine] footer.
    def good_narrator(_ctx: str, _res: ActionResult, _fallback: str) -> str:
        return "Sage smiles warmly from behind the forge."

    host, session = _make_session(tmp_path / "with_narrator", narrator=good_narrator)
    session.start()
    host.send_direct_player_command("/legends create --name Lyra --class artificer --ancestry elf")
    host.send_direct_player_command("/legends status")

    emitted = host.latest_emitted_text
    assert emitted is not None
    assert "Sage smiles warmly from behind the forge." in emitted
    assert "=== Local Legends — Status ===" in emitted
    assert "[Engine]" in emitted

    # 2. With raising narrator: fallback renderer produces full output cleanly.
    def broken_narrator(_ctx: str, _res: ActionResult, _fallback: str) -> str:
        raise RuntimeError("local model timed out")

    host2, session2 = _make_session(tmp_path / "broken_narrator", narrator=broken_narrator)
    session2.start()
    res = host2.send_direct_player_command("/legends create --randomize")
    assert res.ok is True
    emitted2 = host2.latest_emitted_text
    assert emitted2 is not None
    assert "[Engine]" in emitted2
    assert "Suggested next command:" in emitted2


def test_simulated_plugin_update_preserves_external_save(tmp_path: Path) -> None:
    """Replace the entire package directory while the external save directory persists."""
    repo_src = Path(__file__).resolve().parents[2] / "src" / "local_legends"
    assert repo_src.is_dir()

    plugin_v1 = tmp_path / "plugin_v1"
    plugin_v2 = tmp_path / "plugin_v2"
    external_save = tmp_path / "external_save"

    shutil.copytree(repo_src, plugin_v1 / "local_legends")

    # Step 1: Run a session from plugin_v1 saving into external_save.
    v1_script = f"""
import json, random
from datetime import datetime, timezone
from pathlib import Path
from local_legends.hermes_adapter.contract import EventOrigin
from local_legends.hermes_adapter.session import LocalLegendsSession

class MiniHost:
    def __init__(self, save_dir):
        self.save_dir = save_dir
        self.handlers = {{}}
    def register_command_handler(self, ns, h): self.handlers[ns] = h
    def register_tools(self, tools): pass
    def set_system_prompt_context(self, ctx): pass
    def get_persistent_data_dir(self): return self.save_dir
    def get_event_origin(self, raw): return raw
    def emit_text(self, text): pass

clock = lambda: datetime(2026, 12, 11, 15, 0, 0, tzinfo=timezone.utc)
host = MiniHost(Path({str(external_save)!r}))
session = LocalLegendsSession(host, clock=clock, rng=random.Random(7))
assert session.start().code == "ONBOARDING_STARTED"
assert session.handle_tool_call(
    "local_legends_create_character",
    {{"name": "Sera", "class": "scholar", "ancestry": "gnome", "appearance": "skip"}},
).ok
assert session.handle_text_command(
    {VALID_VERIFY_HARNESS_CMD!r},
    origin=EventOrigin.DIRECT_PLAYER,
).ok
assert session.handle_text_command(
    "/legends buy {STARTER_ITEM_ID}",
    origin=EventOrigin.DIRECT_PLAYER,
).ok
print(json.dumps(session.profile.to_dict(), sort_keys=True))
"""

    env_v1 = {**os.environ, "PYTHONPATH": str(plugin_v1)}
    proc_v1 = subprocess.run(
        [sys.executable, "-c", v1_script],
        env=env_v1,
        capture_output=True,
        text=True,
        check=True,
    )
    saved_v1_state: dict[str, Any] = json.loads(proc_v1.stdout.strip())
    assert (external_save / "profile.json").is_file()

    # Step 2: Completely delete plugin_v1 and install a fresh plugin_v2 copy.
    shutil.rmtree(plugin_v1)
    assert not plugin_v1.exists()
    shutil.copytree(repo_src, plugin_v2 / "local_legends")

    # Step 3: Load from external_save using plugin_v2 and confirm state matches 100%.
    v2_script = f"""
import json, random
from datetime import datetime, timezone
from pathlib import Path
from local_legends.hermes_adapter.session import LocalLegendsSession

class MiniHost:
    def __init__(self, save_dir):
        self.save_dir = save_dir
    def register_command_handler(self, ns, h): pass
    def register_tools(self, tools): pass
    def set_system_prompt_context(self, ctx): pass
    def get_persistent_data_dir(self): return self.save_dir
    def get_event_origin(self, raw): return raw
    def emit_text(self, text): pass

clock = lambda: datetime(2026, 12, 11, 16, 0, 0, tzinfo=timezone.utc)
host = MiniHost(Path({str(external_save)!r}))
session = LocalLegendsSession(host, clock=clock, rng=random.Random(8))
res = session.start()
assert res.ok and res.code == "LOADED", res
print(json.dumps(session.profile.to_dict(), sort_keys=True))
"""

    env_v2 = {**os.environ, "PYTHONPATH": str(plugin_v2)}
    proc_v2 = subprocess.run(
        [sys.executable, "-c", v2_script],
        env=env_v2,
        capture_output=True,
        text=True,
        check=True,
    )
    loaded_v2_state: dict[str, Any] = json.loads(proc_v2.stdout.strip())
    assert loaded_v2_state == saved_v1_state
    assert loaded_v2_state["characters"][0]["name"] == "Sera"
    assert "forge_install_harness" in loaded_v2_state["completed_quests"]
    assert loaded_v2_state["inventory"][0]["item_id"] == STARTER_ITEM_ID
