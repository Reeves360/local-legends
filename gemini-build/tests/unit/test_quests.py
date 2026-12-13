"""Unit tests for Milestone 4 — quest lifecycle, deterministic verifiers, and bounties."""

from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta, timezone

import pytest

from local_legends.engine import balance
from local_legends.engine.character import build_character
from local_legends.engine.models import Profile
from local_legends.engine.party import add_character, switch_active_character
from local_legends.engine.progression import cumulative_xp_for_level
from local_legends.engine.quests import (
    accept_quest,
    complete_quest,
    count_bounties_on_utc_date,
    get_available_quests,
    normalize_target_key,
)
from local_legends.engine.quests_data import BOUNTY_QUESTS
from local_legends.engine.verifiers import verify_structured_evidence


class FakeClock:
    """Deterministic injectable clock for quest and daily bounty cap tests."""

    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **kwargs: int) -> None:
        self.current = self.current + timedelta(**kwargs)


T0_DT = datetime(2026, 12, 10, 23, 0, 0, tzinfo=timezone.utc)
T0_ISO = "2026-12-10T23:00:00Z"


def _make_profile() -> Profile:
    prof = Profile(profile_id="prof_q", created_at=T0_ISO, updated_at=T0_ISO)
    char = build_character(
        created_at=T0_ISO,
        character_id="c1",
        name="Lyra",
        character_class=balance.ALLOWED_CLASSES[0],
        ancestry="elf",
        rng=random.Random(1),
    )
    assert add_character(prof, char).ok is True
    return prof


def _valid_harness_evidence() -> dict:
    return {
        "harness_or_tool": "ollama",
        "output_snippet": "ollama version is 0.5.7",
        "command_run": "ollama --version",
    }


def _valid_benchmark_evidence() -> dict:
    return {
        "model_name": "qwen2.5:3b-q4_k_m",
        "tokens_per_sec": 34.5,
        "context_length": 4096,
        "prompt_eval_tps": 120.2,
        "ttft_ms": 210.5,
        "memory_gb": 2.4,
    }


def test_get_available_quests_lists_starters_and_all_bounties() -> None:
    prof = _make_profile()
    available = get_available_quests(prof)
    avail_ids = {q.id for q in available}

    # Starter quests with no prerequisites are available immediately.
    assert "forge_hardware_recon" in avail_ids
    assert "forge_install_harness" in avail_ids
    # Dependent quests are not available yet.
    assert "forge_first_local_inference" not in avail_ids
    assert "models_choose_first_model" not in avail_ids

    # All 4 bounty templates are always listed with target_key_required=True.
    bounties_in_avail = [q for q in available if q.repeatable]
    assert len(bounties_in_avail) == len(BOUNTY_QUESTS) == 4
    assert all(b.target_key_required is True for b in bounties_in_avail)

    # Track filtering works and rejects invalid tracks.
    forge_only = get_available_quests(prof, track="forge")
    assert all(q.track == "forge" for q in forge_only)
    with pytest.raises(ValueError):
        get_available_quests(prof, track="invalid_track")


def test_accept_quest_lifecycle_and_error_guards() -> None:
    prof = _make_profile()
    clock = FakeClock(T0_DT)

    # Unknown ID rejected without mutation.
    snap = copy.deepcopy(prof)
    res_unknown = accept_quest(prof, "dragon_slayer_9000", clock=clock)
    assert res_unknown.ok is False
    assert res_unknown.code == "UNKNOWN_QUEST_ID"
    assert prof == snap

    # Unmet prerequisite rejected without mutation.
    res_prereq = accept_quest(prof, "forge_first_local_inference", clock=clock)
    assert res_prereq.ok is False
    assert res_prereq.code == "PREREQUISITE_NOT_MET"
    assert res_prereq.data["missing_prerequisites"] == ["forge_install_harness"]
    assert prof == snap

    # Valid accept succeeds.
    res_ok = accept_quest(prof, "forge_install_harness", clock=clock)
    assert res_ok.ok is True
    assert res_ok.code == "QUEST_ACCEPTED"
    assert [q.quest_id for q in prof.active_quests] == ["forge_install_harness"]

    # Already active rejected without mutation.
    res_dup = accept_quest(prof, "forge_install_harness", clock=clock)
    assert res_dup.ok is False
    assert res_dup.code == "ALREADY_ACTIVE_QUEST"
    assert len(prof.active_quests) == 1

    # Complete it, then accepting again is rejected as ALREADY_COMPLETED.
    res_done = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence=_valid_harness_evidence(),
        clock=clock,
    )
    assert res_done.ok is True
    assert prof.active_quests == []

    res_again = accept_quest(prof, "forge_install_harness", clock=clock)
    assert res_again.ok is False
    assert res_again.code == "ALREADY_COMPLETED"


def test_retroactive_direct_completion_without_accept_still_enforces_prereqs() -> None:
    prof = _make_profile()
    clock = FakeClock(T0_DT)

    # Direct completion of prerequisite-gated quest fails without mutating state.
    snap = copy.deepcopy(prof)
    res_blocked = complete_quest(
        prof,
        "forge_first_local_inference",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence=_valid_harness_evidence(),
        clock=clock,
    )
    assert res_blocked.ok is False
    assert res_blocked.code == "PREREQUISITE_NOT_MET"
    assert prof == snap

    # Direct completion of starter quest WITHOUT calling accept_quest succeeds (retroactive credit).
    res_ok = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="player_attestation",
        caller_source="player",
        evidence={"note": "Ollama was already installed and running locally before starting."},
        clock=clock,
    )
    assert res_ok.ok is True
    assert res_ok.code == "QUEST_COMPLETED"
    assert "forge_install_harness" in prof.completed_quests
    rec = prof.completed_quests["forge_install_harness"]
    assert rec.character_id == "c1"
    assert rec.completed_at == T0_ISO
    assert rec.xp_awarded == balance.QUEST_TIER_XP["tier_1"] == 100
    assert rec.gold_awarded == 300
    assert prof.characters[0].xp == 100
    assert prof.characters[0].level == 2
    assert prof.gold == 300

    # Dependent quest is now available and can also be completed directly.
    avail_ids = {q.id for q in get_available_quests(prof)}
    assert "forge_first_local_inference" in avail_ids
    assert "forge_install_harness" not in avail_ids


def test_one_time_quest_cannot_be_reclaimed_after_switching_party_member() -> None:
    prof = _make_profile()
    clock = FakeClock(T0_DT)

    # Complete starter quest on Character 1.
    assert complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence=_valid_harness_evidence(),
        clock=clock,
    ).ok is True

    # Level c1 to 25 and recruit/switch to c2.
    prof.characters[0].xp = cumulative_xp_for_level(25)
    prof.characters[0].level = 25
    c2 = build_character(
        created_at=T0_ISO,
        character_id="c2",
        name="Bram",
        character_class="scholar",
        ancestry="dwarf",
        rng=random.Random(2),
    )
    assert add_character(prof, c2).ok is True
    assert switch_active_character(prof, "c2").ok is True

    snap = copy.deepcopy(prof)
    res_reclaim = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence=_valid_harness_evidence(),
        clock=clock,
    )
    assert res_reclaim.ok is False
    assert res_reclaim.code == "ALREADY_COMPLETED"
    assert prof == snap


@pytest.mark.parametrize(
    ("mode", "kwargs"),
    [
        ("structured_evidence", {"evidence": _valid_harness_evidence()}),
        ("player_attestation", {"evidence": {"note": "LLM trying to attest for player"}}),
        (
            "automated_probe",
            {"probe_result": {"passed": True, "probe_id": "probe_harness_version"}},
        ),
    ],
)
def test_llm_caller_is_always_rejected_for_every_verification_mode(
    mode: str, kwargs: dict
) -> None:
    prof = _make_profile()
    snap = copy.deepcopy(prof)
    clock = FakeClock(T0_DT)

    res = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode=mode,
        caller_source="llm",
        clock=clock,
        **kwargs,
    )
    assert res.ok is False
    assert res.code == "LLM_COMPLETION_FORBIDDEN"
    assert prof == snap

    # Also rejected on repeatable bounties.
    res_bounty = complete_quest(
        prof,
        "bounty_benchmark_new_setup",
        verification_mode="structured_evidence",
        caller_source="llm",
        evidence=_valid_benchmark_evidence(),
        target_key="qwen2.5:3b",
        clock=clock,
    )
    assert res_bounty.ok is False
    assert res_bounty.code == "LLM_COMPLETION_FORBIDDEN"
    assert prof == snap


def test_caller_source_strictly_matches_verification_mode() -> None:
    prof = _make_profile()
    snap = copy.deepcopy(prof)
    clock = FakeClock(T0_DT)

    # system cannot submit structured_evidence or player_attestation.
    for mode, ev in (
        ("structured_evidence", _valid_harness_evidence()),
        ("player_attestation", {"note": "System trying to attest"}),
    ):
        res = complete_quest(
            prof,
            "forge_install_harness",
            verification_mode=mode,
            caller_source="system",
            evidence=ev,
            clock=clock,
        )
        assert res.ok is False
        assert res.code == "CALLER_NOT_ALLOWED"
        assert prof == snap

    # player cannot submit automated_probe.
    res_probe_player = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="automated_probe",
        caller_source="player",
        probe_result={"passed": True, "probe_id": "probe_1"},
        clock=clock,
    )
    assert res_probe_player.ok is False
    assert res_probe_player.code == "CALLER_NOT_ALLOWED"
    assert prof == snap

    # system automated_probe failing leaves state unchanged.
    res_probe_fail = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="automated_probe",
        caller_source="system",
        probe_result={"passed": False, "probe_id": "probe_1", "details": "binary not found"},
        clock=clock,
    )
    assert res_probe_fail.ok is False
    assert res_probe_fail.code == "PROBE_FAILED"
    assert prof == snap

    # system automated_probe passing succeeds!
    res_probe_ok = complete_quest(
        prof,
        "forge_install_harness",
        verification_mode="automated_probe",
        caller_source="system",
        probe_result={"passed": True, "probe_id": "probe_1", "details": "ollama 0.5.7 detected"},
        clock=clock,
    )
    assert res_probe_ok.ok is True
    assert prof.completed_quests["forge_install_harness"].verification_mode == "automated_probe"


def test_deterministic_evidence_validation_all_kinds_and_negative_cases() -> None:
    # Valid payloads for every supported evidence_kind.
    valid_samples = {
        "hardware_spec": {"ram_gb": 16, "compute_backend": "cpu", "vram_gb": 0},
        "command_output": _valid_harness_evidence(),
        "model_record": {"model_name": "llama3.2:3b", "quantization": "Q4_K_M", "size_gb": 2.0},
        "benchmark_metrics": _valid_benchmark_evidence(),
        "comparison_report": {
            "subject_a": "qwen2.5:3b Q4_K_M",
            "subject_b": "qwen2.5:3b Q8_0",
            "observation": "Q4_K_M used half the RAM and ran 40% faster with similar quality.",
            "metric_a": 38.2,
            "metric_b": 24.1,
        },
        "audio_pipeline": {
            "engine_name": "piper",
            "mode": "offline_file",
            "sample_result": "Synthesized sage_intro.wav (4.2s) on CPU.",
            "latency_ms": 420.0,
        },
        "workflow_artifact": {
            "tool_or_technique": "Modelfile system prompt",
            "summary": "Created a concise DM system prompt preset and verified output format.",
        },
    }
    for kind, payload in valid_samples.items():
        verdict = verify_structured_evidence(kind, payload)
        assert verdict.ok is True, f"Expected valid payload for {kind}: {verdict}"

    # Extra keys (including forbidden reward injection) rejected.
    injected = dict(_valid_benchmark_evidence())
    injected["xp"] = 99999
    assert verify_structured_evidence("benchmark_metrics", injected).code == "EXTRA_FIELDS_NOT_ALLOWED"

    # Booleans-as-numbers rejected.
    bool_ram = {"ram_gb": True, "compute_backend": "cpu"}
    assert verify_structured_evidence("hardware_spec", bool_ram).code == "INVALID_TYPE"
    bool_ctx = dict(_valid_benchmark_evidence(), context_length=True)
    assert verify_structured_evidence("benchmark_metrics", bool_ctx).code == "INVALID_TYPE"
    bool_tps = dict(_valid_benchmark_evidence(), tokens_per_sec=False)
    assert verify_structured_evidence("benchmark_metrics", bool_tps).code == "INVALID_TYPE"

    # Float where int required rejected.
    float_ctx = dict(_valid_benchmark_evidence(), context_length=4096.5)
    assert verify_structured_evidence("benchmark_metrics", float_ctx).code == "INVALID_TYPE"

    # Out-of-bounds metrics and NaN/Inf rejected.
    assert verify_structured_evidence("hardware_spec", {"ram_gb": 0.5, "compute_backend": "cpu"}).code == "OUT_OF_RANGE"
    assert verify_structured_evidence("benchmark_metrics", dict(_valid_benchmark_evidence(), tokens_per_sec=99999)).code == "OUT_OF_RANGE"
    assert verify_structured_evidence("benchmark_metrics", dict(_valid_benchmark_evidence(), tokens_per_sec=float("nan"))).code == "OUT_OF_RANGE"
    assert verify_structured_evidence("benchmark_metrics", dict(_valid_benchmark_evidence(), tokens_per_sec=float("inf"))).code == "OUT_OF_RANGE"
    assert verify_structured_evidence("benchmark_metrics", dict(_valid_benchmark_evidence(), context_length=64)).code == "OUT_OF_RANGE"

    # Control characters & oversized strings rejected.
    ctrl = dict(_valid_harness_evidence(), output_snippet="ollama\x00version 0.5")
    assert verify_structured_evidence("command_output", ctrl).code == "INVALID_CHARACTERS"
    oversized = dict(_valid_harness_evidence(), output_snippet="a" * 1001)
    assert verify_structured_evidence("command_output", oversized).code == "TOO_LONG"

    # Identical comparison subjects & invalid audio mode rejected.
    same_cmp = {
        "subject_a": "Ollama",
        "subject_b": "ollama",
        "observation": "Comparing the exact same string should fail validation.",
    }
    assert verify_structured_evidence("comparison_report", same_cmp).code == "INVALID_EVIDENCE"
    bad_audio = {"engine_name": "piper", "mode": "telepathy", "sample_result": "output.wav"}
    assert verify_structured_evidence("audio_pipeline", bad_audio).code == "INVALID_EVIDENCE"


def test_bounty_target_key_normalization_dedupe_and_daily_cap_reset() -> None:
    assert normalize_target_key("  Llama3.2:3B   Q4_K_M  ") == "llama3.2:3b q4_k_m"
    assert normalize_target_key("llama3.2:3b q4_k_m") == "llama3.2:3b q4_k_m"

    prof = _make_profile()
    clock = FakeClock(datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc))

    # Missing target_key rejected.
    res_missing = complete_quest(
        prof,
        "bounty_scout_new_model",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence={"model_name": "qwen2.5:3b", "quantization": "Q4_K_M", "size_gb": 2.0},
        clock=clock,
    )
    assert res_missing.ok is False
    assert res_missing.code == "MISSING_TARGET_KEY"

    # First claim succeeds.
    res1 = complete_quest(
        prof,
        "bounty_scout_new_model",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence={"model_name": "qwen2.5:3b", "quantization": "Q4_K_M", "size_gb": 2.0},
        target_key="  Qwen2.5:3B   Q4_K_M ",
        clock=clock,
    )
    assert res1.ok is True
    assert res1.code == "BOUNTY_COMPLETED"
    assert res1.data["target_key"] == "qwen2.5:3b q4_k_m"
    assert prof.bounty_completions[0].xp_awarded == balance.QUEST_TIER_XP["bounty"] == 150
    assert prof.bounty_completions[0].gold_awarded == 450

    # Differently-cased / extra-spaced duplicate target rejected for same bounty template.
    snap = copy.deepcopy(prof)
    res_dup = complete_quest(
        prof,
        "bounty_scout_new_model",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence={"model_name": "qwen2.5:3b", "quantization": "Q4_K_M", "size_gb": 2.0},
        target_key="QWEN2.5:3B    q4_k_m",
        clock=clock,
    )
    assert res_dup.ok is False
    assert res_dup.code == "DUPLICATE_BOUNTY_TARGET"
    assert prof == snap

    # Claiming the same target on a DIFFERENT bounty template is allowed!
    res_other = complete_quest(
        prof,
        "bounty_benchmark_new_setup",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence=_valid_benchmark_evidence(),
        target_key="qwen2.5:3b q4_k_m",
        clock=clock,
    )
    assert res_other.ok is True

    # Fill up to balance.MAX_DAILY_BOUNTIES (5) on 2026-12-10 UTC.
    for idx in range(3, balance.MAX_DAILY_BOUNTIES + 1):
        res_n = complete_quest(
            prof,
            "bounty_scout_new_model",
            verification_mode="structured_evidence",
            caller_source="player",
            evidence={"model_name": f"model-{idx}", "quantization": "Q4_K_M", "size_gb": 1.5},
            target_key=f"model-{idx}",
            clock=clock,
        )
        assert res_n.ok is True

    assert count_bounties_on_utc_date(prof, clock.current.date()) == balance.MAX_DAILY_BOUNTIES

    # 6th bounty on same UTC day is rejected without mutating state.
    snap_cap = copy.deepcopy(prof)
    res_cap = complete_quest(
        prof,
        "bounty_scout_new_model",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence={"model_name": "model-overflow", "quantization": "Q4_K_M", "size_gb": 1.5},
        target_key="model-overflow",
        clock=clock,
    )
    assert res_cap.ok is False
    assert res_cap.code == "DAILY_BOUNTY_CAP"
    assert prof == snap_cap

    # Advancing clock to the next UTC date resets the daily cap!
    clock.advance(hours=15)  # 2026-12-11T01:00:00Z
    res_next_day = complete_quest(
        prof,
        "bounty_scout_new_model",
        verification_mode="structured_evidence",
        caller_source="player",
        evidence={"model_name": "model-next-day", "quantization": "Q4_K_M", "size_gb": 1.5},
        target_key="model-next-day",
        clock=clock,
    )
    assert res_next_day.ok is True
    assert count_bounties_on_utc_date(prof, clock.current.date()) == 1
