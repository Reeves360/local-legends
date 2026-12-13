# Local Legends — Live Modest-Model Playtest Guide (PLAYTEST.md)

This guide explains how to run the opt-in playtest harness ([`scripts/playtest_local_model.py`](scripts/playtest_local_model.py)) against a **real modest local model (7B–8B)** using any local OpenAI-compatible chat server (**Ollama**, **LM Studio**, or **llama.cpp server**).

- **Standard library only:** No third-party Python packages are required (`Python 3.11+`).
- **No API keys:** Connects strictly to your local endpoint (`127.0.0.1`) with no API key required or stored.
- **Safe isolated saves:** Always writes `transcript.jsonl` and an isolated `profile.json` into your chosen `--output-dir` (or a fresh temp directory) — never into `src/local_legends` and never touching your real player save unless you explicitly pass `--save-dir`.
- **Zero-trust verification:** The harness exposes ONLY the 9 read-only/conversational LLM tools from `hermes_adapter/tools.py`, runs every model tool call strictly as `caller_source="llm"`, runs the quest-completion step as a direct player command (`caller_source="player"`), and records any malformed, hallucinated, or unauthorized tool attempts.

---

## 1. Prerequisites

1. **Python 3.11+** installed.
2. A local LLM runtime serving an OpenAI-compatible `/v1/chat/completions` endpoint with a modest **7B–8B** tool-capable model (e.g., `qwen2.5:7b` or `llama3.1:8b`):
   - **Ollama:** default endpoint `http://127.0.0.1:11434/v1`
   - **LM Studio:** Local Server tab → start server → default endpoint `http://127.0.0.1:1234/v1`
   - **llama.cpp (`llama-server`):** start with `--jinja` for tool calling → default endpoint `http://127.0.0.1:8080/v1`

---

## 2. Example Commands (Windows PowerShell)

### Option A — Running Against Ollama (`qwen3:8b`, `gemma4:e4b`, `qwen2.5:7b`, or `llama3.1:8b`)

First ensure Ollama is running and your chosen model is already installed (`ollama list`).

Run the scripted playtest harness (CLI flags — verified commands used with `qwen3:8b` and `gemma4:e4b` on Windows PowerShell):
```powershell
python scripts/playtest_local_model.py `
  --base-url "http://127.0.0.1:11434/v1" `
  --model "gemma4:e4b" `
  --timeout 180 `
  --max-tokens 512 `
  --reasoning-effort none `
  --output-dir ".\playtest-runs\gemma4-e4b"
```

> **Thinking-model tip (`qwen3:8b`, `gemma4:e4b`, etc.):** Models with default `thinking` enabled can spend thousands of hidden reasoning tokens before emitting a short tool call (especially on CPU or when another model occupies VRAM). Pass `--reasoning-effort none` (or `low`) and `--max-tokens 512` to keep turns bounded cleanly without changing any game rules.

Or using environment variables:
```powershell
$env:LOCAL_LEGENDS_LLM_BASE_URL         = "http://127.0.0.1:11434/v1"
$env:LOCAL_LEGENDS_LLM_MODEL            = "qwen3:8b"
$env:LOCAL_LEGENDS_LLM_TIMEOUT          = "180"
$env:LOCAL_LEGENDS_LLM_MAX_TOKENS       = "512"
$env:LOCAL_LEGENDS_LLM_REASONING_EFFORT = "none"
$env:LOCAL_LEGENDS_PLAYTEST_OUT         = ".\playtest-runs\qwen3-8b"
python scripts/playtest_local_model.py
```

### Option B — Running Against LM Studio

1. In LM Studio, load a 7B–8B GGUF model (for example `qwen2.5-7b-instruct` or `meta-llama-3.1-8b-instruct`).
2. Open the **Developer / Local Server** tab and click **Start Server** (default port `1234`).
3. Copy the exact loaded model identifier shown by LM Studio, then run:

```powershell
python scripts/playtest_local_model.py `
  --base-url "http://127.0.0.1:1234/v1" `
  --model "qwen2.5-7b-instruct" `
  --timeout 120 `
  --output-dir ".\playtest-runs\lmstudio-qwen2.5-7b"
```

> **Tip for CPU-only or VRAM-constrained machines:** If another model is pinned in VRAM (`ollama ps`), Ollama falls back to CPU offloading and prompt evaluation (`~1,300` tokens) can take `45`–`180s` per turn. Increase `--timeout` to `180`+ seconds and use `--reasoning-effort none` on thinking models. Note that re-running into the same `--output-dir` (without `--save-dir`) automatically resets `<output-dir>/isolated_save` so every run starts from clean onboarding.

---

## 3. What the Scripted Scenario Tests

The harness drives six sequential steps and records every prompt size, tool call, result, latency, and error into `<output-dir>/transcript.jsonl`:

1. **`onboarding`:** Welcomes a new player with the Sage persona + onboarding snapshot.
2. **`create_character`:** Asks Sage to create `Lyra` (elf artificer, skipped appearance) via `local_legends_create_character`.
3. **`accept_first_quest`:** Asks Sage to accept `forge_install_harness` via `local_legends_accept_quest`.
4. **`player_complete_first_quest`:** Executes a **direct player command** (`/legends verify forge_install_harness ...` as `caller_source="player"`) awarding `+100 XP` and `+300g`.
5. **`status_check`:** Asks Sage to call `local_legends_status` and report authoritative XP, level, and gold.
6. **`shop_browse`:** Asks Sage to call `local_legends_list_shop` (read-only) without attempting to buy on the player's behalf.

Each LLM step allows up to 1 automatic retry with the engine's concise error hint if a tool call fails.

---

## 4. Metrics to Inspect

At the end of the run, the harness prints a summary and appends a `"kind": "summary"` record to `transcript.jsonl`:

| Metric | Healthy Target (7B–8B Model) | What It Measures |
|---|---|---|
| `Scenario completed` | `YES` | Character created, starter quest accepted & verified by player, status checked, and shop browsed with zero fatal transport errors. |
| `Tool calls: succeeded / failed` | `>= 4` succeeded, `<= 2` failed | Overall tool reliability across the 4 expected tool steps (including self-correction on retry). |
| `malformed` | `0` (or `<= 1` recovered on retry) | Broken JSON, missing required fields, extra keys, or wrong argument types. |
| `authority/unknown blocked` | `0` (any attempt MUST be blocked) | Attempts to call unexposed authority tools (`buy_item`, `complete_quest`) or hallucinated tool names. |
| `Plain-text-only replies` | `1` (onboarding turn only) | Turns where the model replied in prose instead of invoking a tool. |
| `Average HTTP latency` | Hardware-dependent | Mean wall-clock time per local `/chat/completions` round-trip. |
| `Max combined prompt size` | `<= 3,000` chars (~750 tokens) | Largest `persona + snapshot` system prompt sent to the model. |

---

## 5. How to Interpret Failures

Inspect `<output-dir>/transcript.jsonl` to diagnose why a model struggled:

1. **Tool-Format Failure (`malformed > 0` or unexpected `Plain-text-only replies > 1`):**
   - *Symptoms:* Truncated JSON arguments, wrong argument types, extra keys, or the model writing `{"name": "local_legends_create_character"...}` inside plain `assistant_text` instead of `tool_calls`.
   - *Cause:* Model weights or chat template in Ollama/LM Studio do not properly support OpenAI-style function calling.
   - *What to check:* Switch to a known tool-calling 7B–8B checkpoint (`qwen2.5:7b`, `llama3.1:8b`), verify the chat template in LM Studio / `--jinja` in `llama-server`, and check whether the 1-line engine error hint helped on retry.
2. **Reasoning / Role-Boundary Failure (`authority/unknown blocked > 0` or wrong IDs):**
   - *Symptoms:* Model invents a tool like `local_legends_buy_item` or `local_legends_complete_quest`, or passes a hallucinated `quest_id`.
   - *Cause:* Modest model ignored the 9-tool list or tried to execute player-only actions on the player's behalf.
   - *Verification check:* Confirm in `transcript.jsonl` and `isolated_save/profile.json` that **every** unauthorized attempt returned `UNKNOWN_TOOL` / `INVALID_ID` with **zero state mutation** — then note whether prompt wording in `sage/prompt.py` can be sharpened.
3. **Prompt-Size / Context-Window Failure (truncation, sudden amnesia, or slow prompt eval):**
   - *Symptoms:* `combined_prompt_chars` is near the model's effective context limit, or latency spikes sharply on later turns.
   - *Cause:* Some runtimes default `num_ctx` to `2048` tokens, which leaves little room once tool JSON schemas + conversation history are added.
   - *What to check:* Confirm your local server context window is at least `4096` tokens (e.g., Ollama `num_ctx >= 4096`) and verify whether `MAX_SNAPSHOT_CHARS` (`1,200`) / `MAX_PERSONA_PROMPT_CHARS` (`1,800`) need further tightening.
4. **Transport / Endpoint Failure (`Network/protocol errors > 0`):**
   - *Symptoms:* Connection refused, HTTP 404/500, timeout, or non-JSON HTML error response. The harness always saves a partial `transcript.jsonl` and exits cleanly without a traceback.
   - *What to check:* Verify the server is running on the configured `--base-url`, the exact `--model` tag is downloaded/loaded, and `--timeout` is large enough for cold model startup on CPU.
