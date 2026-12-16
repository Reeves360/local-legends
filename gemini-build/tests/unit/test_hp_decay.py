"""Comprehensive tests for the HP Decay System, Recovery Potions, and v1->v2 migration.

Covers:
- No decay under 24h; exact 10% loss per 24h at 24h, 48h, and 10 days (faint at 0 HP)
- Whole-party decay including benched characters
- Any recorded activity (`caller_source == "system"`) resets entire party to 100% HP
- Tired state at <= 40% HP and Fainted state at 0 HP in status/sheet/party/snapshot
- Fainted characters cannot be active and cannot earn XP; active faint prompts switch/revive
- Recovery Potion (+40% max HP capped at max, player-caller only, revives fainted, stackable)
- v1 -> v2 migration preserves existing save (Rowan-shaped save) with full HP and zero retroactive decay
- Zero LLM access to HP/heal/activity actions or forbidden fields; zero new LLM tools
- AST proof that `engine/health.py` contains zero wall-clock reads (clock injection only)
- Hermes adapter `pre_llm_call` activity detection & `[Engine]` decay/reset footers
"""

from __future__ import annotations

import ast
import copy
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.dispatcher import dispatch
from local_legends.engine.health import (
    apply_hp_decay,
    health_state,
    hp_pct,
    is_fainted,
    is_tired,
    record_activity,
)
from local_legends.engine.models import Profile
from local_legends.engine.party import add_character, switch_active_character
from local_legends.engine.progression import _award_quest_reward, cumulative_xp_for_level
from local_legends.engine.shop import buy_item, equip_item, use_potion
from local_legends.hermes_adapter import plugin as hermes_plugin
from local_legends.hermes_adapter.tools import LLM_TOOL_SPECS
from local_legends.sage.prompt import MAX_SNAPSHOT_CHARS, build_state_snapshot
from local_legends.sage.renderer import (
    format_hp_bar,
    render_engine_footer,
    render_fallback_response,
    render_party,
    render_sheet,
    render_status,
)
from local_legends.storage.save_store import PROFILE_FILENAME, load_profile
from tests.adapter.test_hermes_plugin_wiring import FakeHermesCtx

T0 = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-15T10:00:00Z"


def _make_two_member_party(*, gold: int = 500) -> Profile:
    prof = Profile(profile_id="prof_hp", created_at=T0_ISO, updated_at=T0_ISO, last_activity=T0_ISO)
    c1 = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Rowan",
        character_class="artificer",
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, c1).ok is True
    # Level c1 to 25 so slot 2 unlocks cleanly.
    c1.xp = cumulative_xp_for_level(25)
    c1.level = 25
    prof.lifetime_xp = c1.xp
    prof.unlocked_slots = 2

    c2 = build_character(
        created_at=T0_ISO,
        character_id="c2",
        name="Bram",
        character_class="ranger",
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof, c2).ok is True
    prof.gold = gold
    return prof


def test_no_decay_under_24h() -> None:
    prof = _make_two_member_party()
    res = apply_hp_decay(prof, now=T0 + timedelta(hours=23, minutes=59, seconds=59))
    assert res.ok is True
    assert res.code == "NO_DECAY"
    assert res.data["changed"] is False
    assert prof.characters[0].hp == 100
    assert prof.characters[1].hp == 100
    assert prof.last_activity == T0_ISO


def test_decay_at_24h_48h_and_10_days_hits_whole_party_including_benched() -> None:
    # 24h -> -10% for both active and benched
    prof24 = _make_two_member_party()
    res24 = apply_hp_decay(prof24, now=T0 + timedelta(hours=24))
    assert res24.ok is True
    assert res24.code == "PARTY_HP_DECAYED"
    assert prof24.characters[0].hp == 90
    assert prof24.characters[1].hp == 90
    footer24 = render_engine_footer(res24, profile=prof24)
    assert footer24 == "[Engine] Party HP -10% (no interaction for 24h)"

    # Re-calling 1 hour later (total 25h) does NOT double-decay (idempotent interval advance).
    res25 = apply_hp_decay(prof24, now=T0 + timedelta(hours=25))
    assert res25.code == "NO_DECAY"
    assert prof24.characters[0].hp == 90
    assert prof24.characters[1].hp == 90

    # 48h -> -20% for whole party
    prof48 = _make_two_member_party()
    res48 = apply_hp_decay(prof48, now=T0 + timedelta(hours=48))
    assert res48.ok is True
    assert prof48.characters[0].hp == 80
    assert prof48.characters[1].hp == 80
    assert render_engine_footer(res48, profile=prof48) == (
        "[Engine] Party HP -20% (no interaction for 48h)"
    )

    # 10 days (240h) -> -100% -> entire party faints at 0 HP, active_character_id cleared!
    prof10d = _make_two_member_party()
    res10d = apply_hp_decay(prof10d, now=T0 + timedelta(days=10))
    assert res10d.ok is True
    assert prof10d.characters[0].hp == 0
    assert prof10d.characters[1].hp == 0
    assert is_fainted(prof10d.characters[0]) is True
    assert is_fainted(prof10d.characters[1]) is True
    assert prof10d.active_character_id is None
    assert res10d.data["active_character_fainted"] is True
    event_types = [ev.event_type for ev in res10d.events]
    assert "PARTY_HP_DECAYED" in event_types
    assert "ACTIVE_CHARACTER_FAINTED" in event_types


def test_tired_threshold_and_fainted_markers_in_renderer_and_snapshot() -> None:
    prof = _make_two_member_party()
    # 6 days inactive -> 40 HP (40% = TIRED)
    apply_hp_decay(prof, now=T0 + timedelta(days=6))
    rowan, bram = prof.characters
    assert rowan.hp == 40
    assert hp_pct(rowan) == 40
    assert is_tired(rowan) is True
    assert is_fainted(rowan) is False
    assert health_state(rowan) == "tired"

    # Make benched Bram fainted (0 HP) while Rowan stays tired (40 HP).
    bram.hp = 0
    assert is_fainted(bram) is True
    assert is_tired(bram) is False
    assert health_state(bram) == "fainted"

    # 41 HP is healthy, not tired.
    rowan.hp = 41
    assert is_tired(rowan) is False
    rowan.hp = 40
    assert is_tired(rowan) is True

    assert "[TIRED]" in format_hp_bar(rowan)
    assert "[FAINTED]" in format_hp_bar(bram)

    status_txt = render_status(prof, clock=lambda: T0 + timedelta(days=6))
    assert "40/100 HP" in status_txt
    assert "[TIRED]" in status_txt
    assert "Fainted Party Members: Bram" in status_txt

    sheet_txt = render_sheet(prof)
    assert "HP: 40/100 HP" in sheet_txt
    assert "[TIRED]" in sheet_txt

    party_txt = render_party(prof)
    assert "[TIRED]" in party_txt
    assert "[FAINTED]" in party_txt
    assert "40/100 HP" in party_txt
    assert "0/100 HP" in party_txt

    snap = build_state_snapshot(prof, clock=lambda: T0 + timedelta(days=6))
    assert len(snap) <= MAX_SNAPSHOT_CHARS
    assert "HP: 40% [TIRED]" in snap
    assert "Fainted: Bram" in snap


def test_fainted_characters_cannot_be_active_or_earn_xp() -> None:
    prof = _make_two_member_party()
    # Faint benched Bram only.
    prof.characters[1].hp = 0

    switch_err = switch_active_character(prof, "c2")
    assert switch_err.ok is False
    assert switch_err.code == "CHARACTER_FAINTED"
    assert prof.active_character_id == "c1"

    # Now faint active Rowan via 10 days of decay -> active_character_id becomes None.
    apply_hp_decay(prof, now=T0 + timedelta(days=10))
    assert prof.active_character_id is None

    # Cannot earn XP via internal reward helper or complete_quest dispatcher.
    xp_before = prof.characters[0].xp
    reward_err = _award_quest_reward(prof, 100)
    assert reward_err.ok is False
    assert reward_err.code == "NO_ACTIVE_CHARACTER"
    assert prof.characters[0].xp == xp_before

    quest_err = dispatch(
        prof,
        "complete_quest",
        {
            "quest_id": "forge_install_harness",
            "verification_mode": "player_attestation",
            "evidence": {"player_note": "Ollama is installed and running locally."},
        },
        caller_source="player",
        clock=lambda: T0 + timedelta(days=10),
    )
    assert quest_err.ok is False
    assert quest_err.code == "NO_ACTIVE_CHARACTER"
    assert prof.characters[0].xp == xp_before

    # Even if someone tampered active_character_id onto a fainted char directly in memory,
    # _award_quest_reward still blocks XP!
    prof.active_character_id = "c1"
    tampered_err = _award_quest_reward(prof, 100)
    assert tampered_err.ok is False
    assert tampered_err.code == "CHARACTER_FAINTED"
    assert prof.characters[0].xp == xp_before


def test_any_recorded_activity_resets_entire_party_including_benched_and_fainted() -> None:
    prof = _make_two_member_party()
    # 10 days inactive -> both fainted.
    apply_hp_decay(prof, now=T0 + timedelta(days=10))
    assert prof.characters[0].hp == 0
    assert prof.characters[1].hp == 0
    assert prof.active_character_id is None

    t_active = T0 + timedelta(days=10, hours=1)
    t_active_iso = "2026-12-25T11:00:00Z"
    res = dispatch(
        prof,
        "record_activity",
        {"timestamp": t_active_iso},
        caller_source="system",
        clock=lambda: t_active,
    )
    assert res.ok is True
    assert res.code == "ACTIVITY_RECORDED"
    assert res.data["hp_reset"] is True
    assert prof.characters[0].hp == balance.MAX_CHARACTER_HP
    assert prof.characters[1].hp == balance.MAX_CHARACTER_HP
    assert prof.active_character_id == "c1"
    assert prof.last_activity == t_active_iso
    footer = render_engine_footer(res, profile=prof)
    assert "Party HP restored to 100%" in footer


def test_recovery_potion_heals_40_pct_capped_at_max_revives_and_player_only() -> None:
    prof = _make_two_member_party(gold=500)
    # Buy 2 stackable potions as player.
    b1 = buy_item(prof, balance.POTION_ITEM_ID, caller_source="player", clock=lambda: T0)
    b2 = buy_item(prof, balance.POTION_ITEM_ID, caller_source="player", clock=lambda: T0)
    assert b1.ok is True and b2.ok is True
    assert prof.gold == 500 - 2 * balance.POTION_PRICE
    inv = next(e for e in prof.inventory if e.item_id == balance.POTION_ITEM_ID)
    assert inv.quantity == 2

    # Potions cannot be equipped.
    eq_err = equip_item(prof, balance.POTION_ITEM_ID, caller_source="player", clock=lambda: T0)
    assert eq_err.ok is False
    assert eq_err.code == "ITEM_NOT_EQUIPPABLE"

    # Full HP rejects without consuming a potion.
    full_err = use_potion(prof, caller_source="player", clock=lambda: T0)
    assert full_err.ok is False
    assert full_err.code == "ALREADY_FULL_HP"
    assert inv.quantity == 2

    # Faint Bram (0 HP) and hurt Rowan to 80 HP (cap check).
    prof.characters[0].hp = 80
    prof.characters[1].hp = 0

    # LLM and system callers rejected with zero mutation!
    before_snapshot = copy.deepcopy(prof.to_dict())
    for bad_caller in ("llm", "system"):
        res_bad = dispatch(
            prof,
            "use_potion",
            {"character_id": "c2"},
            caller_source=bad_caller,
            clock=lambda: T0,
        )
        assert res_bad.ok is False
        assert prof.to_dict() == before_snapshot

    # Player uses potion on fainted Bram -> revives 0 -> 40 HP!
    revive_res = dispatch(
        prof,
        "use_potion",
        {"character_id": "c2"},
        caller_source="player",
        clock=lambda: T0,
    )
    assert revive_res.ok is True
    assert revive_res.code == "POTION_USED"
    assert prof.characters[1].hp == 40
    assert revive_res.data["revived"] is True
    assert revive_res.data["remaining_potions"] == 1
    assert "REVIVED!" in render_engine_footer(revive_res, profile=prof)

    # Player uses second potion on Rowan at 80 HP -> capped at 100 HP (+20 actual heal)!
    cap_res = dispatch(
        prof,
        "use_potion",
        {"character_id": "c1"},
        caller_source="player",
        clock=lambda: T0,
    )
    assert cap_res.ok is True
    assert prof.characters[0].hp == 100
    assert cap_res.data["heal_amount"] == 20
    assert cap_res.data["remaining_potions"] == 0
    assert not any(e.item_id == balance.POTION_ITEM_ID for e in prof.inventory)


def test_llm_rejected_for_hp_activity_and_forbidden_fields_and_no_new_llm_tools() -> None:
    prof = _make_two_member_party()
    prof.characters[0].hp = 50
    before = copy.deepcopy(prof.to_dict())

    # Exact 9 LLM tools — zero HP/heal/activity tools added!
    assert len(LLM_TOOL_SPECS) == 9
    tool_names = [spec.name for spec in LLM_TOOL_SPECS]
    for forbidden in ("potion", "heal", "hp", "activity", "decay"):
        assert all(forbidden not in name for name in tool_names)

    # LLM cannot invoke record_activity or use_potion.
    for action, payload in (
        ("record_activity", {"timestamp": T0_ISO}),
        ("use_potion", {"character_id": "c1"}),
    ):
        res = dispatch(prof, action, payload, caller_source="llm", clock=lambda: T0)
        assert res.ok is False
        assert res.code == "LLM_ACTION_FORBIDDEN"
        assert prof.to_dict() == before

    # Player also cannot forge record_activity (system-only).
    res_player_act = dispatch(
        prof, "record_activity", {"timestamp": T0_ISO}, caller_source="player", clock=lambda: T0
    )
    assert res_player_act.ok is False
    assert res_player_act.code == "CALLER_NOT_ALLOWED"

    # Forbidden HP/timestamp fields rejected in any payload.
    for key, val in (
        ("hp", 100),
        ("max_hp", 999),
        ("heal_amount", 40),
        ("last_activity", T0_ISO),
    ):
        res_forbid = dispatch(
            prof, "status", {key: val}, caller_source="llm", clock=lambda: T0
        )
        assert res_forbid.ok is False
        assert res_forbid.code == "FORBIDDEN_PARAMETER"
        assert prof.to_dict() == before


def test_rowan_real_v1_save_migrates_cleanly_with_full_hp_and_no_retroactive_decay(
    tmp_path: Path,
) -> None:
    """Reproduces Rowan's exact v1 save format and verifies zero retroactive decay on migration."""
    save_dir = tmp_path / "rowan_v1"
    save_dir.mkdir()
    rowan_v1 = {
        "active_character_id": "char_8114adfd2fcfce55",
        "active_quests": [],
        "bounty_completions": [],
        "characters": [
            {
                "ancestry": "elf",
                "appearance": {
                    "build": None,
                    "eyes": "amber",
                    "facial_hair": None,
                    "hair": "silver",
                    "height": None,
                    "makeup": None,
                    "skin": None,
                },
                "class": "artificer",
                "created_at": "2026-12-15T05:06:59Z",
                "equipped": {
                    "cloak": None,
                    "title": None,
                    "trinket": None,
                    "weapon": "item_quantized_shortblade",
                },
                "gender": "nonbinary",
                "id": "char_8114adfd2fcfce55",
                "level": 6,
                "name": "Rowan",
                "xp": 652,
            }
        ],
        "completed_quests": {
            "forge_install_harness": {
                "base_xp": 100,
                "bonus_xp": 0,
                "character_id": "char_8114adfd2fcfce55",
                "completed_at": "2026-12-15T05:06:59Z",
                "effective_xp": 100,
                "gold_awarded": 300,
                "verification_mode": "structured_evidence",
            }
        },
        "created_at": "2026-12-15T01:54:09Z",
        "gold": 750,
        "inventory": [
            {
                "acquired_at": "2026-12-15T05:08:15Z",
                "item_id": "item_quantized_shortblade",
                "quantity": 1,
            }
        ],
        "lifetime_xp": 652,
        "preferences": {"concise_mode": False},
        "profile_id": "prof_d613448ed3174a99",
        "schema_version": 1,
        "unlocked_slots": 1,
        "updated_at": "2026-12-15T05:08:15Z",
    }
    (save_dir / PROFILE_FILENAME).write_text(json.dumps(rowan_v1, indent=2), encoding="utf-8")

    # Even 14 days later, migration sets last_activity = migration time -> 100 HP, NO retroactive decay!
    mig_time = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    loaded = load_profile(save_dir=save_dir, clock=lambda: mig_time)
    assert loaded.ok is True
    assert loaded.code == "MIGRATED_AND_LOADED"
    assert loaded.profile is not None
    assert loaded.profile.schema_version == 2
    assert loaded.profile.characters[0].name == "Rowan"
    assert loaded.profile.characters[0].xp == 652
    assert loaded.profile.gold == 750
    assert loaded.profile.characters[0].hp == 100
    assert loaded.profile.last_activity == "2026-12-29T12:00:00Z"

    # Immediate decay check right after migration causes zero decay.
    decay_after = apply_hp_decay(loaded.profile, now=mig_time)
    assert decay_after.code == "NO_DECAY"
    assert loaded.profile.characters[0].hp == 100


def test_hermes_adapter_pre_llm_call_records_activity_and_resets_decayed_party(
    tmp_path: Path,
) -> None:
    clock_box = {"now": T0}
    save_dir = tmp_path / "adapter_hp"
    ctx = FakeHermesCtx()
    hermes_plugin.register(
        ctx,
        save_dir_resolver=lambda: save_dir,
        clock=lambda: clock_box["now"],
        rng=random.Random(11),
    )
    cmd = ctx.commands["legends"]["handler"]
    hooks = {h["hook_name"]: h["callback"] for h in ctx.hooks}

    # Create character at T0.
    cmd("create --name Rowan --class artificer --ancestry elf")
    # Advance clock 48h -> /legends status shows decayed HP + [Engine] decay footer!
    clock_box["now"] = T0 + timedelta(hours=48)
    status_after_48h = cmd("status")
    assert "80/100 HP" in status_after_48h
    assert "[Engine] Party HP -20% (no interaction for 48h)" in status_after_48h

    # Now player sends a chat message -> pre_llm_call records activity and resets HP to 100%!
    clock_box["now"] = T0 + timedelta(hours=48, minutes=5)
    pre_res = hooks["pre_llm_call"](session_id="sess-hp", turn_id="turn-hp-1")
    assert pre_res is not None
    assert "HP: 100%" in pre_res["context"]
    assert "Party HP restored to 100%" in pre_res["context"]

    # Transform hook attaches the HP reset [Engine] footer for that turn.
    rewritten = hooks["transform_llm_output"](
        response_text="Welcome back to the forge, Rowan!",
        session_id="sess-hp",
        turn_id="turn-hp-1",
    )
    assert rewritten is not None
    assert "[Engine] Party HP restored to 100% (activity recorded)" in rewritten

    # Next non-game turn when already at 100% HP produces NO footer!
    clock_box["now"] = T0 + timedelta(hours=48, minutes=10)
    hooks["pre_llm_call"](session_id="sess-hp", turn_id="turn-hp-2")
    assert (
        hooks["transform_llm_output"](
            response_text="Paris is the capital of France.",
            session_id="sess-hp",
            turn_id="turn-hp-2",
        )
        is None
    )


def test_engine_health_module_has_zero_wall_clock_reads() -> None:
    """AST proof that engine/health.py never reads wall clock (clock injection only)."""
    health_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "local_legends"
        / "engine"
        / "health.py"
    )
    tree = ast.parse(health_path.read_text(encoding="utf-8"), filename=str(health_path))
    forbidden_attrs = {"now", "utcnow", "today", "time", "monotonic", "perf_counter"}
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in forbidden_attrs:
                violations.append(f"line {node.lineno}: .{node.func.attr}()")
    assert not violations, f"Wall-clock reads found in engine/health.py: {violations}"
