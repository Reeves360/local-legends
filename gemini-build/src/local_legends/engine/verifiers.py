"""Deterministic quest evidence, attestation, and automated-probe verifiers.

All validation is 100% deterministic with zero LLM grading:
- Rejects extra/unexpected keys (including forbidden reward keys like `xp`, `gold`, `level`).
- Rejects wrong types and booleans-as-numbers (`isinstance(True, int)` trap).
- Rejects NaN / Infinity floats, control characters (`ord < 32` or `127`),
  oversized strings, and out-of-bounds numeric metrics.

Documented Metric Bounds:
- `ram_gb`: `[1.0, 4096.0]` GB (covers modest 2-4 GB SBCs up to multi-TB workstations)
- `vram_gb`: `[0.0, 2048.0]` GB (0.0 allowed for CPU-only machines)
- `size_gb`: `[0.05, 1000.0]` GB (covers tiny ~50 MB embeddings up to massive weights)
- `tokens_per_sec`: `[0.05, 10000.0]` tok/s (covers slow CPU runs up to extreme accelerators)
- `prompt_eval_tps`: `[0.05, 100000.0]` tok/s
- `context_length`: `[128, 2_000_000]` integer tokens
- `ttft_ms` / `latency_ms`: `[0.1, 600_000.0]` ms (0.1 ms up to 10 minutes)
- `memory_gb`: `[0.05, 4096.0]` GB
- `metric_a` / `metric_b`: `[0.0, 100000.0]`
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from local_legends.engine.quests_data import QuestDefinition

# =============================================================================
# Documented Deterministic Bounds (All Tested & Enforced)
# =============================================================================

MIN_RAM_GB: Final[float] = 1.0
MAX_RAM_GB: Final[float] = 4096.0

MIN_VRAM_GB: Final[float] = 0.0
MAX_VRAM_GB: Final[float] = 2048.0

MIN_MODEL_SIZE_GB: Final[float] = 0.05
MAX_MODEL_SIZE_GB: Final[float] = 1000.0

MIN_TOKENS_PER_SEC: Final[float] = 0.05
MAX_TOKENS_PER_SEC: Final[float] = 10000.0

MIN_PROMPT_EVAL_TPS: Final[float] = 0.05
MAX_PROMPT_EVAL_TPS: Final[float] = 100000.0

MIN_CONTEXT_LENGTH: Final[int] = 128
MAX_CONTEXT_LENGTH: Final[int] = 2_000_000

MIN_LATENCY_MS: Final[float] = 0.1
MAX_LATENCY_MS: Final[float] = 600_000.0

MIN_MEMORY_GB: Final[float] = 0.05
MAX_MEMORY_GB: Final[float] = 4096.0

MIN_COMPARISON_METRIC: Final[float] = 0.0
MAX_COMPARISON_METRIC: Final[float] = 100000.0

ALLOWED_AUDIO_MODES: Final[tuple[str, ...]] = (
    "stt",
    "tts",
    "stt_and_tts",
    "offline_file",
)

SUPPORTED_EVIDENCE_KINDS: Final[frozenset[str]] = frozenset(
    {
        "hardware_spec",
        "command_output",
        "model_record",
        "benchmark_metrics",
        "comparison_report",
        "audio_pipeline",
        "workflow_artifact",
    }
)


@dataclass(frozen=True, slots=True)
class VerificationResult:
    """Outcome of deterministic quest verification."""

    ok: bool
    code: str
    message: str


class _EvidenceError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _require_mapping(payload: Any, *, name: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise _EvidenceError("INVALID_PAYLOAD_TYPE", f"{name} must be a mapping/object.")
    return payload


def _check_keys(
    mapping: Mapping[str, Any],
    *,
    required: frozenset[str],
    optional: frozenset[str],
    context: str,
) -> None:
    allowed = required | optional
    extra = sorted(set(mapping.keys()) - allowed)
    if extra:
        raise _EvidenceError(
            "EXTRA_FIELDS_NOT_ALLOWED",
            f"Unexpected key(s) in {context}: {', '.join(extra)}.",
        )
    missing = sorted(required - set(mapping.keys()))
    if missing:
        raise _EvidenceError(
            "MISSING_REQUIRED_FIELD",
            f"Missing required key(s) in {context}: {', '.join(missing)}.",
        )


def _require_str(
    value: Any,
    *,
    field: str,
    min_len: int,
    max_len: int,
) -> str:
    if not isinstance(value, str):
        raise _EvidenceError("INVALID_TYPE", f"{field} must be a string.")
    if _has_control_chars(value):
        raise _EvidenceError(
            "INVALID_CHARACTERS", f"{field} must not contain control characters."
        )
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise _EvidenceError(
            "INVALID_EVIDENCE", f"{field} must be at least {min_len} character(s)."
        )
    if len(cleaned) > max_len:
        raise _EvidenceError(
            "TOO_LONG", f"{field} must be at most {max_len} character(s)."
        )
    return cleaned


def _optional_str(
    value: Any,
    *,
    field: str,
    min_len: int,
    max_len: int,
) -> str | None:
    if value is None:
        return None
    return _require_str(value, field=field, min_len=min_len, max_len=max_len)


def _require_int(
    value: Any,
    *,
    field: str,
    minimum: int,
    maximum: int,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _EvidenceError("INVALID_TYPE", f"{field} must be an integer.")
    if value < minimum or value > maximum:
        raise _EvidenceError(
            "OUT_OF_RANGE",
            f"{field} must be between {minimum} and {maximum} (got {value}).",
        )
    return value


def _require_number(
    value: Any,
    *,
    field: str,
    minimum: float,
    maximum: float,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _EvidenceError("INVALID_TYPE", f"{field} must be a number.")
    num = float(value)
    if math.isnan(num) or math.isinf(num):
        raise _EvidenceError("OUT_OF_RANGE", f"{field} must be a finite number.")
    if num < minimum or num > maximum:
        raise _EvidenceError(
            "OUT_OF_RANGE",
            f"{field} must be between {minimum} and {maximum} (got {value}).",
        )
    return num


def _optional_number(
    value: Any,
    *,
    field: str,
    minimum: float,
    maximum: float,
) -> float | None:
    if value is None:
        return None
    return _require_number(value, field=field, minimum=minimum, maximum=maximum)


def _verify_hardware_spec(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"ram_gb", "compute_backend"}),
        optional=frozenset({"vram_gb", "cpu_info"}),
        context="hardware_spec",
    )
    _require_number(
        data["ram_gb"], field="ram_gb", minimum=MIN_RAM_GB, maximum=MAX_RAM_GB
    )
    _require_str(data["compute_backend"], field="compute_backend", min_len=2, max_len=40)
    _optional_number(
        data.get("vram_gb"), field="vram_gb", minimum=MIN_VRAM_GB, maximum=MAX_VRAM_GB
    )
    _optional_str(data.get("cpu_info"), field="cpu_info", min_len=2, max_len=120)


def _verify_command_output(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"harness_or_tool", "output_snippet"}),
        optional=frozenset({"command_run"}),
        context="command_output",
    )
    _require_str(data["harness_or_tool"], field="harness_or_tool", min_len=2, max_len=80)
    snippet = _require_str(
        data["output_snippet"], field="output_snippet", min_len=4, max_len=1000
    )
    if not any(ch.isalnum() for ch in snippet):
        raise _EvidenceError(
            "INVALID_EVIDENCE",
            "output_snippet must contain at least one alphanumeric character.",
        )
    _optional_str(data.get("command_run"), field="command_run", min_len=2, max_len=200)


def _verify_model_record(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"model_name", "quantization", "size_gb"}),
        optional=frozenset({"harness", "notes"}),
        context="model_record",
    )
    _require_str(data["model_name"], field="model_name", min_len=2, max_len=120)
    _require_str(data["quantization"], field="quantization", min_len=2, max_len=40)
    _require_number(
        data["size_gb"],
        field="size_gb",
        minimum=MIN_MODEL_SIZE_GB,
        maximum=MAX_MODEL_SIZE_GB,
    )
    _optional_str(data.get("harness"), field="harness", min_len=2, max_len=80)
    _optional_str(data.get("notes"), field="notes", min_len=2, max_len=300)


def _verify_benchmark_metrics(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"model_name", "tokens_per_sec", "context_length"}),
        optional=frozenset({"prompt_eval_tps", "ttft_ms", "memory_gb", "notes"}),
        context="benchmark_metrics",
    )
    _require_str(data["model_name"], field="model_name", min_len=2, max_len=120)
    _require_number(
        data["tokens_per_sec"],
        field="tokens_per_sec",
        minimum=MIN_TOKENS_PER_SEC,
        maximum=MAX_TOKENS_PER_SEC,
    )
    _require_int(
        data["context_length"],
        field="context_length",
        minimum=MIN_CONTEXT_LENGTH,
        maximum=MAX_CONTEXT_LENGTH,
    )
    _optional_number(
        data.get("prompt_eval_tps"),
        field="prompt_eval_tps",
        minimum=MIN_PROMPT_EVAL_TPS,
        maximum=MAX_PROMPT_EVAL_TPS,
    )
    _optional_number(
        data.get("ttft_ms"),
        field="ttft_ms",
        minimum=MIN_LATENCY_MS,
        maximum=MAX_LATENCY_MS,
    )
    _optional_number(
        data.get("memory_gb"),
        field="memory_gb",
        minimum=MIN_MEMORY_GB,
        maximum=MAX_MEMORY_GB,
    )
    _optional_str(data.get("notes"), field="notes", min_len=2, max_len=300)


def _verify_comparison_report(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"subject_a", "subject_b", "observation"}),
        optional=frozenset({"metric_a", "metric_b"}),
        context="comparison_report",
    )
    subj_a = _require_str(data["subject_a"], field="subject_a", min_len=2, max_len=120)
    subj_b = _require_str(data["subject_b"], field="subject_b", min_len=2, max_len=120)
    if subj_a.casefold() == subj_b.casefold():
        raise _EvidenceError(
            "INVALID_EVIDENCE",
            "subject_a and subject_b must be two distinct subjects to compare.",
        )
    _require_str(data["observation"], field="observation", min_len=10, max_len=1000)
    _optional_number(
        data.get("metric_a"),
        field="metric_a",
        minimum=MIN_COMPARISON_METRIC,
        maximum=MAX_COMPARISON_METRIC,
    )
    _optional_number(
        data.get("metric_b"),
        field="metric_b",
        minimum=MIN_COMPARISON_METRIC,
        maximum=MAX_COMPARISON_METRIC,
    )


def _verify_audio_pipeline(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"engine_name", "mode", "sample_result"}),
        optional=frozenset({"latency_ms"}),
        context="audio_pipeline",
    )
    _require_str(data["engine_name"], field="engine_name", min_len=2, max_len=80)
    mode = _require_str(data["mode"], field="mode", min_len=2, max_len=32).casefold()
    if mode not in ALLOWED_AUDIO_MODES:
        raise _EvidenceError(
            "INVALID_EVIDENCE",
            f"mode must be one of: {', '.join(ALLOWED_AUDIO_MODES)}.",
        )
    _require_str(data["sample_result"], field="sample_result", min_len=4, max_len=500)
    _optional_number(
        data.get("latency_ms"),
        field="latency_ms",
        minimum=MIN_LATENCY_MS,
        maximum=MAX_LATENCY_MS,
    )


def _verify_workflow_artifact(data: Mapping[str, Any]) -> None:
    _check_keys(
        data,
        required=frozenset({"tool_or_technique", "summary"}),
        optional=frozenset({"sample_output"}),
        context="workflow_artifact",
    )
    _require_str(
        data["tool_or_technique"], field="tool_or_technique", min_len=2, max_len=120
    )
    _require_str(data["summary"], field="summary", min_len=10, max_len=1000)
    _optional_str(
        data.get("sample_output"), field="sample_output", min_len=1, max_len=1000
    )


_EVIDENCE_VALIDATORS = {
    "hardware_spec": _verify_hardware_spec,
    "command_output": _verify_command_output,
    "model_record": _verify_model_record,
    "benchmark_metrics": _verify_benchmark_metrics,
    "comparison_report": _verify_comparison_report,
    "audio_pipeline": _verify_audio_pipeline,
    "workflow_artifact": _verify_workflow_artifact,
}


def verify_structured_evidence(
    evidence_kind: str, evidence: Any
) -> VerificationResult:
    """Deterministically validate a structured_evidence payload for `evidence_kind`."""
    validator = _EVIDENCE_VALIDATORS.get(evidence_kind)
    if validator is None:
        return VerificationResult(
            ok=False,
            code="UNKNOWN_EVIDENCE_KIND",
            message=f"Unknown evidence_kind {evidence_kind!r}.",
        )
    try:
        mapping = _require_mapping(evidence, name="evidence")
        validator(mapping)
    except _EvidenceError as exc:
        return VerificationResult(ok=False, code=exc.code, message=exc.message)
    return VerificationResult(
        ok=True,
        code="VERIFIED",
        message=f"Structured evidence verified ({evidence_kind}).",
    )


def verify_player_attestation(evidence: Any) -> VerificationResult:
    """Deterministically validate a player_attestation confirmation payload."""
    try:
        mapping = _require_mapping(evidence, name="evidence")
        _check_keys(
            mapping,
            required=frozenset({"note"}),
            optional=frozenset({"environment"}),
            context="player_attestation",
        )
        _require_str(mapping["note"], field="note", min_len=5, max_len=500)
        _optional_str(
            mapping.get("environment"), field="environment", min_len=2, max_len=120
        )
    except _EvidenceError as exc:
        return VerificationResult(ok=False, code=exc.code, message=exc.message)
    return VerificationResult(
        ok=True,
        code="VERIFIED",
        message="Player attestation verified.",
    )


def verify_automated_probe(probe_result: Any) -> VerificationResult:
    """Deterministically validate a system-supplied automated_probe result."""
    try:
        mapping = _require_mapping(probe_result, name="probe_result")
        _check_keys(
            mapping,
            required=frozenset({"passed", "probe_id"}),
            optional=frozenset({"details"}),
            context="probe_result",
        )
        if not isinstance(mapping["passed"], bool):
            raise _EvidenceError("INVALID_TYPE", "probe_result.passed must be a boolean.")
        _require_str(mapping["probe_id"], field="probe_id", min_len=1, max_len=80)
        _optional_str(mapping.get("details"), field="details", min_len=0, max_len=500)
        if not mapping["passed"]:
            detail = mapping.get("details")
            msg = f"Automated probe failed: {detail}" if detail else "Automated probe did not pass."
            return VerificationResult(ok=False, code="PROBE_FAILED", message=msg)
    except _EvidenceError as exc:
        return VerificationResult(ok=False, code=exc.code, message=exc.message)
    return VerificationResult(
        ok=True,
        code="VERIFIED",
        message="Automated probe passed.",
    )


def verify_quest_submission(
    quest: QuestDefinition,
    *,
    verification_mode: str,
    evidence: Any = None,
    probe_result: Any = None,
) -> VerificationResult:
    """Dispatch deterministic verification for a quest based on `verification_mode`."""
    if verification_mode == "structured_evidence":
        return verify_structured_evidence(quest.evidence_kind, evidence)
    if verification_mode == "player_attestation":
        return verify_player_attestation(evidence)
    if verification_mode == "automated_probe":
        return verify_automated_probe(probe_result)
    return VerificationResult(
        ok=False,
        code="UNSUPPORTED_VERIFICATION_MODE",
        message=f"Unsupported verification mode {verification_mode!r}.",
    )


__all__ = [
    "ALLOWED_AUDIO_MODES",
    "MAX_COMPARISON_METRIC",
    "MAX_CONTEXT_LENGTH",
    "MAX_LATENCY_MS",
    "MAX_MEMORY_GB",
    "MAX_MODEL_SIZE_GB",
    "MAX_PROMPT_EVAL_TPS",
    "MAX_RAM_GB",
    "MAX_TOKENS_PER_SEC",
    "MAX_VRAM_GB",
    "MIN_COMPARISON_METRIC",
    "MIN_CONTEXT_LENGTH",
    "MIN_LATENCY_MS",
    "MIN_MEMORY_GB",
    "MIN_MODEL_SIZE_GB",
    "MIN_PROMPT_EVAL_TPS",
    "MIN_RAM_GB",
    "MIN_TOKENS_PER_SEC",
    "MIN_VRAM_GB",
    "SUPPORTED_EVIDENCE_KINDS",
    "VerificationResult",
    "verify_automated_probe",
    "verify_player_attestation",
    "verify_quest_submission",
    "verify_structured_evidence",
]
