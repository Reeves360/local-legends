"""Static V1 quest catalog for Local Legends.

Contains 45 one-time core quests across 5 local-LLM tracks (9 quests per track,
totaling 13,050 one-time XP under provisional `balance.QUEST_TIER_XP`) plus 4
repeatable Lab Bounty templates.

Design guarantees:
- All XP rewards are resolved exclusively from `balance.QUEST_TIER_XP[quest.tier]`.
- Harness-agnostic: offers alternatives (Ollama, LM Studio, llama.cpp, Jan,
  KoboldCpp, vLLM) and never requires a dedicated GPU or specific vendor.
- Accessible on modest hardware: CPU-only setups and offline audio-file paths
  satisfy all hardware-sensitive quests.
- Retroactive credit: existing setups can be verified with evidence or player
  attestation without reinstalling.
- Zero invented Hermes APIs anywhere in quest descriptions or evidence rules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from local_legends.engine import balance


@dataclass(frozen=True, slots=True)
class QuestDefinition:
    """Immutable definition of a V1 local-LLM quest or repeatable bounty."""

    id: str
    title: str
    track: str
    tier: str
    prerequisites: tuple[str, ...]
    repeatable: bool
    target_key_required: bool
    verification_modes: tuple[str, ...]
    evidence_kind: str
    sage_brief: str

    @property
    def xp_reward(self) -> int:
        """Resolve XP strictly from `balance.QUEST_TIER_XP`."""
        return balance.QUEST_TIER_XP[self.tier]

    @property
    def gold_reward(self) -> int:
        """Resolve gold strictly from `xp_reward * balance.GOLD_PER_XP`."""
        return self.xp_reward * balance.GOLD_PER_XP


_STD_MODES: tuple[str, ...] = ("structured_evidence", "player_attestation")
_PROBE_AND_STD_MODES: tuple[str, ...] = (
    "automated_probe",
    "structured_evidence",
    "player_attestation",
)


# =============================================================================
# Track 1: The Forge — Harness & Foundations (9 quests: 3x T1, 4x T2, 2x T3 = 2,200 XP)
# =============================================================================

_FORGE_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="forge_hardware_recon",
        title="Survey the Dungeon Hardware",
        track="forge",
        tier="tier_1",
        prerequisites=(),
        repeatable=False,
        target_key_required=False,
        verification_modes=_PROBE_AND_STD_MODES,
        evidence_kind="hardware_spec",
        sage_brief=(
            "Objective: Learn your system's RAM, CPU, and optional GPU/VRAM budget so you can "
            "size models safely (CPU-only machines are completely welcome). "
            "Evidence: Submit your RAM in GB and compute backend (e.g. cpu, cuda, metal, rocm, vulkan), "
            "or confirm via player attestation."
        ),
    ),
    QuestDefinition(
        id="forge_install_harness",
        title="Kindle a Local LLM Harness",
        track="forge",
        tier="tier_1",
        prerequisites=(),
        repeatable=False,
        target_key_required=False,
        verification_modes=_PROBE_AND_STD_MODES,
        evidence_kind="command_output",
        sage_brief=(
            "Objective: Install or verify any local LLM runtime (such as Ollama, LM Studio, "
            "llama.cpp, Jan, KoboldCpp, or vLLM). Already installed? No need to reinstall! "
            "Evidence: Submit the harness name and version banner output (e.g. from `--version` "
            "or About screen), or confirm via player attestation."
        ),
    ),
    QuestDefinition(
        id="forge_first_local_inference",
        title="Speak the First Local Spark",
        track="forge",
        tier="tier_1",
        prerequisites=("forge_install_harness",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="command_output",
        sage_brief=(
            "Objective: Run a complete prompt-and-response inference locally on your own machine "
            "using any small model (even a 1B-3B CPU model works great). "
            "Evidence: Submit your harness name and a short snippet of the local response, "
            "or confirm via player attestation."
        ),
    ),
    QuestDefinition(
        id="forge_local_api_endpoint",
        title="Open the Localhost Gate",
        track="forge",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_PROBE_AND_STD_MODES,
        evidence_kind="command_output",
        sage_brief=(
            "Objective: Query your harness's local OpenAI-compatible or native HTTP API on "
            "localhost (e.g. Ollama `/api/tags`, LM Studio local server, or llama-server `/v1/models`). "
            "Evidence: Submit the tool/harness name and a snippet of the localhost API response."
        ),
    ),
    QuestDefinition(
        id="forge_system_prompt_craft",
        title="Forge a Custom System Prompt",
        track="forge",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Configure a reusable system prompt or preset (e.g. Modelfile, LM Studio "
            "system preset, or llama.cpp `--system-prompt`) and verify it changes tone or format. "
            "Evidence: Submit the technique used and a summary of the behavioral change observed."
        ),
    ),
    QuestDefinition(
        id="forge_model_storage_paths",
        title="Map the Model Vault",
        track="forge",
        tier="tier_2",
        prerequisites=("forge_install_harness",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Locate where your harness stores model weights on disk and check disk "
            "usage (and optionally configure a custom model directory environment variable). "
            "Evidence: Summarize your vault path convention and disk footprint findings."
        ),
    ),
    QuestDefinition(
        id="forge_offline_airplane_trial",
        title="The Air-Gapped Trial",
        track="forge",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Prove true local independence by running an inference with network access "
            "disabled or pointing strictly at loopback (`127.0.0.1`). "
            "Evidence: Summarize how you verified offline execution and what model answered."
        ),
    ),
    QuestDefinition(
        id="forge_second_harness_compare",
        title="Dual-Forge Comparison",
        track="forge",
        tier="tier_3",
        prerequisites=("forge_local_api_endpoint",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Try a second local runtime or interface (e.g. comparing Ollama vs. "
            "llama.cpp CLI, LM Studio, or Jan) to understand UX, memory, and speed trade-offs. "
            "Evidence: Submit both harness names and your concrete observation comparing them."
        ),
    ),
    QuestDefinition(
        id="forge_reproducible_preset",
        title="Seal a Reproducible Local Profile",
        track="forge",
        tier="tier_3",
        prerequisites=("forge_system_prompt_craft", "forge_local_api_endpoint"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Package a reproducible model setup (custom Modelfile, saved preset JSON, "
            "or launch script with explicit context/temperature/seed flags) you can reload anytime. "
            "Evidence: Describe the preset format and key parameters locked in."
        ),
    ),
)

# =============================================================================
# Track 2: Models & Quantization (9 quests: 2x T1, 4x T2, 3x T3 = 2,550 XP)
# =============================================================================

_MODELS_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="models_choose_first_model",
        title="Select a Blade Fitted to Your Hardware",
        track="models",
        tier="tier_1",
        prerequisites=("forge_hardware_recon",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="model_record",
        sage_brief=(
            "Objective: Choose and download (or verify an existing) local model sized for your "
            "RAM/VRAM (e.g. 1B-4B Q4_K_M on 8 GB RAM, 7B-9B Q4_K_M on 16 GB RAM). "
            "Evidence: Submit the model name, quantization label, and approximate file size in GB."
        ),
    ),
    QuestDefinition(
        id="models_decode_gguf_names",
        title="Read the Runes of Quantization",
        track="models",
        tier="tier_1",
        prerequisites=("models_choose_first_model",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Inspect a model card or manifest and break down parameter count, context "
            "limit, and quantization suffix (such as Q4_K_M, Q5_K_M, Q8_0, or IQ4_XS). "
            "Evidence: Summarize what each part of your chosen model tag means."
        ),
    ),
    QuestDefinition(
        id="models_compare_quants",
        title="Weigh Two Quantizations",
        track="models",
        tier="tier_2",
        prerequisites=("models_decode_gguf_names",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Run the same prompt on two different quantization levels (e.g. Q4_K_M vs. "
            "Q6_K or Q8_0, or two tiny quants on modest RAM) and compare memory, speed, and quality. "
            "Evidence: Submit both quant labels and what differences you observed."
        ),
    ),
    QuestDefinition(
        id="models_compare_families",
        title="Duel of Model Families",
        track="models",
        tier="tier_2",
        prerequisites=("models_choose_first_model",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Test two distinct open-weight model families (e.g. Qwen vs. Llama, "
            "Gemma vs. Phi, or Mistral vs. SmolLM) on the same practical task. "
            "Evidence: Submit both model identifiers and your side-by-side takeaway."
        ),
    ),
    QuestDefinition(
        id="models_specialist_coder",
        title="Recruit a Local Code Smith",
        track="models",
        tier="tier_2",
        prerequisites=("models_choose_first_model",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="model_record",
        sage_brief=(
            "Objective: Pull or test a coding-focused local model (even a lightweight 1.5B-7B "
            "coder model) and use it to write or explain a small script locally. "
            "Evidence: Submit the coder model name, quantization, and size in GB."
        ),
    ),
    QuestDefinition(
        id="models_reasoning_vs_instruct",
        title="Thinker vs. Sprinter",
        track="models",
        tier="tier_2",
        prerequisites=("models_compare_families",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Compare a chain-of-thought/reasoning model against a standard instruct "
            "model on a multi-step logic puzzle and observe latency vs. accuracy. "
            "Evidence: Submit both model names and your comparison observation."
        ),
    ),
    QuestDefinition(
        id="models_embedding_scout",
        title="Forge Local Embeddings",
        track="models",
        tier="tier_3",
        prerequisites=("models_choose_first_model", "forge_local_api_endpoint"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="model_record",
        sage_brief=(
            "Objective: Download and invoke a tiny local embedding model (typically < 0.5 GB, "
            "fast on any CPU) to generate vector embeddings for sample text. "
            "Evidence: Submit the embedding model name, quantization/precision, and size in GB."
        ),
    ),
    QuestDefinition(
        id="models_vision_multimodal",
        title="Grant Sight to the Forge",
        track="models",
        tier="tier_3",
        prerequisites=("models_choose_first_model",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="model_record",
        sage_brief=(
            "Objective: Run a compact local vision-language model (e.g. a 2B-7B VLM on CPU or GPU) "
            "to describe or extract text from a local image file. "
            "Evidence: Submit the VLM name, quantization, and size in GB."
        ),
    ),
    QuestDefinition(
        id="models_task_routing_matrix",
        title="Draft Your Local Model Roster",
        track="models",
        tier="tier_3",
        prerequisites=("models_compare_quants", "models_specialist_coder"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Document a personal 3-role model roster tailored to your machine (fast "
            "drafting model, primary reasoning/chat model, and specialist coder/embedding model). "
            "Evidence: Summarize your chosen roster and why each model fits your hardware."
        ),
    ),
)

# =============================================================================
# Track 3: Voice STT/TTS & Audio Pipelines (9 quests: 1x T1, 5x T2, 3x T3 = 2,700 XP)
# =============================================================================

_VOICE_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="voice_audio_stack_survey",
        title="Inspect the Echo Chamber",
        track="voice",
        tier="tier_1",
        prerequisites=("forge_hardware_recon",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Check your OS audio devices or prepare an offline WAV test clip (no mic "
            "or speakers required — file-based audio workflows are fully supported). "
            "Evidence: Summarize your chosen voice path (live audio or offline WAV files)."
        ),
    ),
    QuestDefinition(
        id="voice_install_local_stt",
        title="Awaken Local Ears (STT)",
        track="voice",
        tier="tier_2",
        prerequisites=("voice_audio_stack_survey",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Install or verify any local speech-to-text engine (e.g. whisper.cpp, "
            "faster-whisper, Vosk, or Moonshine — tiny/base models run briskly on CPU). "
            "Evidence: Submit engine name, mode (`stt` or `offline_file`), and a sample transcript."
        ),
    ),
    QuestDefinition(
        id="voice_install_local_tts",
        title="Awaken a Local Voice (TTS)",
        track="voice",
        tier="tier_2",
        prerequisites=("voice_audio_stack_survey",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Install or verify any local text-to-speech engine (e.g. Piper, Kokoro, "
            "Coqui, or OS offline TTS) and synthesize speech to speakers or a local WAV file. "
            "Evidence: Submit engine name, mode (`tts` or `offline_file`), and output details."
        ),
    ),
    QuestDefinition(
        id="voice_stt_accuracy_test",
        title="Trial of Clear Speech",
        track="voice",
        tier="tier_2",
        prerequisites=("voice_install_local_stt",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Transcribe a technical sentence containing local-LLM terms (like GGUF, "
            "quantization, or localhost) from mic or WAV clip and inspect transcription accuracy. "
            "Evidence: Submit the STT engine, mode, and resulting transcript snippet."
        ),
    ),
    QuestDefinition(
        id="voice_tts_persona_tuning",
        title="Tune Sage's Voice Timbre",
        track="voice",
        tier="tier_2",
        prerequisites=("voice_install_local_tts",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Compare at least two local TTS voices or adjust speaking speed/pitch and "
            "export or play a clean sample narration line. "
            "Evidence: Submit engine name, mode, and which voice/speed settings worked best."
        ),
    ),
    QuestDefinition(
        id="voice_vad_or_chunking",
        title="Tame Silence with VAD or Chunking",
        track="voice",
        tier="tier_2",
        prerequisites=("voice_install_local_stt",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Enable Voice Activity Detection (e.g. Silero VAD) or audio chunking on "
            "a longer recording so your STT engine skips dead silence efficiently. "
            "Evidence: Summarize the VAD or chunking method and what improved."
        ),
    ),
    QuestDefinition(
        id="voice_stt_to_llm_chain",
        title="Whisper Into the Forge",
        track="voice",
        tier="tier_3",
        prerequisites=("voice_install_local_stt", "forge_first_local_inference"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Pipe a local STT transcript (live mic or WAV file) directly into your "
            "local LLM and receive a grounded text answer. "
            "Evidence: Submit engine name, mode, and a brief snippet of the transcript-to-LLM output."
        ),
    ),
    QuestDefinition(
        id="voice_llm_to_tts_narrator",
        title="Let the Dungeon Speak Back",
        track="voice",
        tier="tier_3",
        prerequisites=("voice_install_local_tts", "forge_first_local_inference"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Feed a local LLM response into your local TTS engine to play audio or "
            "write a narrated WAV file cleanly without markdown clutter. "
            "Evidence: Submit engine name, mode, and notes on audio quality or output file."
        ),
    ),
    QuestDefinition(
        id="voice_full_local_loop",
        title="Complete the Local Voice Loop",
        track="voice",
        tier="tier_3",
        prerequisites=("voice_stt_to_llm_chain", "voice_llm_to_tts_narrator"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="audio_pipeline",
        sage_brief=(
            "Objective: Execute an end-to-end local audio -> STT -> LLM -> TTS round-trip "
            "(either live hands-free or offline WAV-in to WAV-out) and note total turnaround time. "
            "Evidence: Submit the combined pipeline name, mode (`stt_and_tts` or `offline_file`), "
            "and turnaround result."
        ),
    ),
)

# =============================================================================
# Track 4: Plugins, Tools & Workflows (9 quests: 1x T1, 4x T2, 4x T3 = 2,900 XP)
# =============================================================================

_PLUGINS_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="plugins_structured_json_output",
        title="Bind the Output in Strict JSON",
        track="plugins",
        tier="tier_1",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Constrain a local model to emit valid JSON (via grammar/JSON mode or a "
            "clear schema prompt) and parse it with a real JSON parser. "
            "Evidence: Summarize the method used and confirm valid JSON parsing."
        ),
    ),
    QuestDefinition(
        id="plugins_first_tool_call",
        title="Invoke a Local Tool Call",
        track="plugins",
        tier="tier_2",
        prerequisites=("plugins_structured_json_output", "forge_local_api_endpoint"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Test function/tool calling with any local model and harness (or a small "
            "script invoking a read-only calculator/clock tool) and inspect the structured arguments. "
            "Evidence: Summarize the model, tool called, and verified argument structure."
        ),
    ),
    QuestDefinition(
        id="plugins_try_extension",
        title="Equip a Local Plugin or Extension",
        track="plugins",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Install or enable any third-party or built-in plugin, extension, or MCP "
            "tool server in your preferred local LLM workflow and run one safe read-only action. "
            "Evidence: Submit the plugin/extension name and what task it performed."
        ),
    ),
    QuestDefinition(
        id="plugins_file_context_grounding",
        title="Ground Answers in a Local Document",
        track="plugins",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Feed a local markdown or text document into your model context and ask a "
            "specific question that can only be answered accurately from that file. "
            "Evidence: Summarize the workflow and confirm the model cited the file accurately."
        ),
    ),
    QuestDefinition(
        id="plugins_safe_permission_audit",
        title="Audit Your Tool Permissions",
        track="plugins",
        tier="tier_2",
        prerequisites=("plugins_try_extension",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Review which directories, network hosts, or shell actions your local "
            "tools/plugins can access and apply least-privilege read-only defaults where possible. "
            "Evidence: Summarize the permission boundary you verified or tightened."
        ),
    ),
    QuestDefinition(
        id="plugins_local_rag_index",
        title="Build a Local Knowledge Vault (RAG)",
        track="plugins",
        tier="tier_3",
        prerequisites=("models_embedding_scout", "plugins_file_context_grounding"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Index a small folder of local notes with local embeddings and run a "
            "retrieval-augmented query that surfaces the right passage before answering. "
            "Evidence: Summarize your retrieval stack, chunking approach, and test query result."
        ),
    ),
    QuestDefinition(
        id="plugins_schema_error_recovery",
        title="Defend Against Malformed Model Output",
        track="plugins",
        tier="tier_3",
        prerequisites=("plugins_first_tool_call",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Intentionally trigger or simulate malformed JSON / wrong tool arguments "
            "from a modest local model and verify your validation or retry loop catches it safely. "
            "Evidence: Describe the failure case tested and how deterministic validation handled it."
        ),
    ),
    QuestDefinition(
        id="plugins_connect_local_editor",
        title="Link a Local Model to Your Editor or CLI",
        track="plugins",
        tier="tier_3",
        prerequisites=("forge_local_api_endpoint", "models_specialist_coder"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Connect your local LLM endpoint to a code editor plugin or terminal helper "
            "(e.g. Continue, Cline, Aider, or a CLI script) and run a local code-explanation request. "
            "Evidence: Summarize the client/editor integration and confirm local completion."
        ),
    ),
    QuestDefinition(
        id="plugins_multi_step_workflow",
        title="Chain Two Local Tools Together",
        track="plugins",
        tier="tier_3",
        prerequisites=("plugins_first_tool_call", "plugins_try_extension"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Run a two-step local workflow where one tool gathers local data (e.g. "
            "reading a file or listing notes) and the model synthesizes a clean final summary. "
            "Evidence: Summarize both steps and the verified final output."
        ),
    ),
)

# =============================================================================
# Track 5: Benchmarking & Performance Tuning (9 quests: 1x T1, 5x T2, 3x T3 = 2,700 XP)
# =============================================================================

_BENCHMARK_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="bench_baseline_speed",
        title="Take the First Speed Reading",
        track="benchmark",
        tier="tier_1",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_PROBE_AND_STD_MODES,
        evidence_kind="benchmark_metrics",
        sage_brief=(
            "Objective: Measure baseline generation speed (tokens/sec) and context length on your "
            "primary local model (e.g. `ollama run --verbose`, `llama-bench`, or LM Studio stats). "
            "Evidence: Submit model name, tokens_per_sec, and context_length."
        ),
    ),
    QuestDefinition(
        id="bench_ttft_prompt_eval",
        title="Measure Prompt Eval & First Token",
        track="benchmark",
        tier="tier_2",
        prerequisites=("bench_baseline_speed",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="benchmark_metrics",
        sage_brief=(
            "Objective: Feed a multi-paragraph prompt (~500-1500 tokens) and record both prompt "
            "evaluation speed (`prompt_eval_tps`) or time-to-first-token (`ttft_ms`) alongside tok/s. "
            "Evidence: Submit your benchmark metrics including prompt_eval_tps or ttft_ms."
        ),
    ),
    QuestDefinition(
        id="bench_memory_footprint",
        title="Weigh RAM & VRAM Under Load",
        track="benchmark",
        tier="tier_2",
        prerequisites=("bench_baseline_speed", "forge_hardware_recon"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="benchmark_metrics",
        sage_brief=(
            "Objective: Monitor real memory consumption (system RAM and/or GPU VRAM) while a "
            "model is actively generating so you know your safe headroom. "
            "Evidence: Submit model name, tokens_per_sec, context_length, and memory_gb."
        ),
    ),
    QuestDefinition(
        id="bench_context_window_scaling",
        title="Stretch the Context Window",
        track="benchmark",
        tier="tier_2",
        prerequisites=("bench_memory_footprint",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Test the same model at two context sizes (e.g. 2048 vs. 8192 tokens) and "
            "observe how KV-cache memory and latency scale on your hardware. "
            "Evidence: Submit both context settings and your measured observation."
        ),
    ),
    QuestDefinition(
        id="bench_sampling_parameters",
        title="Calibrate Temperature & Samplers",
        track="benchmark",
        tier="tier_2",
        prerequisites=("forge_first_local_inference",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Compare low-temperature deterministic sampling (e.g. temp 0.0-0.2) against "
            "higher-temperature creative sampling (e.g. temp 0.8-1.0, min_p/top_p) on identical prompts. "
            "Evidence: Submit both sampler configs and the behavioral differences observed."
        ),
    ),
    QuestDefinition(
        id="bench_threads_or_offload",
        title="Tune Threads or GPU Offload Layers",
        track="benchmark",
        tier="tier_2",
        prerequisites=("bench_baseline_speed",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Adjust CPU thread count (for CPU-only runs) or GPU offload layers / flash "
            "attention (if you have a GPU) and compare tokens/sec before and after. "
            "Evidence: Submit both configurations and the resulting speed change."
        ),
    ),
    QuestDefinition(
        id="bench_kv_cache_quantization",
        title="Compress the KV Cache",
        track="benchmark",
        tier="tier_3",
        prerequisites=("bench_context_window_scaling",),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="comparison_report",
        sage_brief=(
            "Objective: Compare default FP16 KV cache against quantized KV cache (e.g. Q8_0 or "
            "Q4_0 KV cache) or reduced batch size to reclaim memory at longer contexts. "
            "Evidence: Submit both settings and the memory/quality trade-off you measured."
        ),
    ),
    QuestDefinition(
        id="bench_personal_eval_suite",
        title="Build a 5-Prompt Personal Eval Suite",
        track="benchmark",
        tier="tier_3",
        prerequisites=("models_compare_families", "bench_sampling_parameters"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Objective: Assemble 5 real prompts you actually care about (coding, summarization, "
            "extraction, reasoning, tone) and score at least two local models against them. "
            "Evidence: Summarize your 5-prompt rubric and which model won for your workload."
        ),
    ),
    QuestDefinition(
        id="bench_full_setup_scorecard",
        title="Inscribe the Master Benchmark Scorecard",
        track="benchmark",
        tier="tier_3",
        prerequisites=("bench_ttft_prompt_eval", "bench_threads_or_offload"),
        repeatable=False,
        target_key_required=False,
        verification_modes=_STD_MODES,
        evidence_kind="benchmark_metrics",
        sage_brief=(
            "Objective: Run your tuned setup end-to-end and record a complete scorecard (model, "
            "tokens_per_sec, prompt_eval_tps, context_length, and memory_gb). "
            "Evidence: Submit the full benchmark metrics from your tuned local run."
        ),
    ),
)

# =============================================================================
# Repeatable Lab Bounty Templates (4 templates, 150 XP each from balance.py)
# =============================================================================

_BOUNTY_QUESTS: tuple[QuestDefinition, ...] = (
    QuestDefinition(
        id="bounty_scout_new_model",
        title="Lab Bounty: Scout a New Local Model",
        track="bounty",
        tier="bounty",
        prerequisites=(),
        repeatable=True,
        target_key_required=True,
        verification_modes=_STD_MODES,
        evidence_kind="model_record",
        sage_brief=(
            "Repeatable Bounty: Download and test a model you have not claimed before "
            "(provide a unique `target_key`, e.g. `qwen2.5:3b-q4_k_m`). "
            "Evidence: Submit model_name, quantization, and size_gb."
        ),
    ),
    QuestDefinition(
        id="bounty_benchmark_new_setup",
        title="Lab Bounty: Benchmark a New Quant or Setup",
        track="bounty",
        tier="bounty",
        prerequisites=(),
        repeatable=True,
        target_key_required=True,
        verification_modes=_PROBE_AND_STD_MODES,
        evidence_kind="benchmark_metrics",
        sage_brief=(
            "Repeatable Bounty: Benchmark a new model/quantization/hardware configuration "
            "(provide a unique `target_key`, e.g. `llama3.2:3b-q5_k_m-cpu`). "
            "Evidence: Submit model_name, tokens_per_sec, and context_length."
        ),
    ),
    QuestDefinition(
        id="bounty_test_new_plugin",
        title="Lab Bounty: Test a New Plugin or Tool",
        track="bounty",
        tier="bounty",
        prerequisites=(),
        repeatable=True,
        target_key_required=True,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Repeatable Bounty: Try a new local plugin, MCP tool server, or CLI extension "
            "(provide a unique `target_key`, e.g. `plugin:sqlite-reader`). "
            "Evidence: Submit the tool/plugin name and a summary of your test run."
        ),
    ),
    QuestDefinition(
        id="bounty_prompt_craft_challenge",
        title="Lab Bounty: Prompt-Craft Evaluation Trial",
        track="bounty",
        tier="bounty",
        prerequisites=(),
        repeatable=True,
        target_key_required=True,
        verification_modes=_STD_MODES,
        evidence_kind="workflow_artifact",
        sage_brief=(
            "Repeatable Bounty: Design and test a distinct prompt-engineering or constraint "
            "challenge on a local model (provide a unique `target_key`, e.g. `json-extractor-v1`). "
            "Evidence: Submit the technique and a summary of what passed or failed."
        ),
    ),
)


CORE_QUESTS: tuple[QuestDefinition, ...] = (
    *_FORGE_QUESTS,
    *_MODELS_QUESTS,
    *_VOICE_QUESTS,
    *_PLUGINS_QUESTS,
    *_BENCHMARK_QUESTS,
)

BOUNTY_QUESTS: tuple[QuestDefinition, ...] = _BOUNTY_QUESTS

ALL_QUESTS: tuple[QuestDefinition, ...] = (*CORE_QUESTS, *BOUNTY_QUESTS)

QUEST_REGISTRY: Mapping[str, QuestDefinition] = MappingProxyType(
    {quest.id: quest for quest in ALL_QUESTS}
)


def get_quest(quest_id: str) -> QuestDefinition | None:
    """Look up a quest definition by immutable slug ID."""
    return QUEST_REGISTRY.get(quest_id)


__all__ = [
    "ALL_QUESTS",
    "BOUNTY_QUESTS",
    "CORE_QUESTS",
    "QUEST_REGISTRY",
    "QuestDefinition",
    "get_quest",
]
