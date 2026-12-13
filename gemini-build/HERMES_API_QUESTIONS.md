# Local Legends — Hermes API Verification Checklist (`H-02`–`H-10`)

> **How to use this document:**
> Copy and paste this entire file to an assistant (or developer) running on the target PC with direct access to the real **Hermes** installation, source code, and documentation.
>
> **Important instructions for the responder:**
> - Answer ONLY from the real Hermes installation/docs you can inspect.
> - Do **not** guess, extrapolate, or invent undocumented APIs. If Hermes does not support a capability, say so explicitly and quote the relevant docs/source paths.
> - Include exact file paths, schema/manifest examples, function signatures, and version numbers where available.
> - **Context note (`H-01`):** Local Legends' core engine (`src/local_legends/engine/`, `storage/`, `sage/`) is already implemented in pure **Python 3.11+ (stdlib-only)** as our working runtime assumption. Please still confirm under **H-02** what Python interpreter / plugin runtime Hermes uses to load plugins.
> - Once answered, these answers will be used to implement **Milestone 9 Phase B** (real Hermes manifest and host wiring) against the provisional contract already defined in `src/local_legends/hermes_adapter/`.

---

## H-02: Plugin Manifest, Discovery, Lifecycle & Runtime Environment

### What Local Legends Needs
The exact format, filename, directory location, lifecycle hooks, and Python runtime environment Hermes uses to discover, install, load, reload, and unload a plugin.

### Why
Local Legends has not invented a manifest file or entry point yet. We need to package `local_legends` cleanly so Hermes discovers it without manual hacks and so updating the plugin replaces only plugin code (never the external player save file).

### What a Good Answer Looks Like
- Exact plugin installation directory path(s) on Windows/macOS/Linux.
- Exact manifest filename and format (e.g., JSON/YAML/TOML/Python metadata), with a minimal working example from Hermes docs or an existing official plugin.
- Exact entry-point signature / lifecycle callbacks (load, enable, disable, unload, session start/end).
- Confirmation of the exact Python version, virtualenv/isolation behavior, and `sys.path` setup when Hermes loads a plugin (confirming `H-01` Python 3.11+ compatibility).

### Where the Answer Plugs Into the Adapter
- New Phase B files: plugin manifest at repository root (or Hermes-required path) and `src/local_legends/hermes_adapter/plugin.py` (or Hermes-required entry point) that constructs `LocalLegendsSession` (`src/local_legends/hermes_adapter/session.py`) and calls `session.start()`.

---

## H-03: Slash / Text Command Interception

### What Local Legends Needs
A deterministic mechanism to intercept player-typed text commands under our namespace (`/legends ...` — e.g., `/legends status`, `/legends verify ...`, `/legends buy ...`) and route them directly to Python code **without** passing through the LLM.

### Why
All authoritative gameplay actions (quest evidence submission, quest confirmation, buying, equipping, unequipping, saving, loading) and deterministic MUD views must work reliably even on modest local models or when the LLM is offline/slow. Commands are currently namespaced under `/legends` (`engine/balance.py: COMMAND_NAMESPACE`) to avoid colliding with Hermes' own built-in commands.

### What a Good Answer Looks Like
- Whether Hermes supports plugin-registered slash commands, prefix commands, or pre-LLM message hooks.
- Exact registration API, signature of the handler callback, and whether Hermes splits arguments or passes the raw command string.
- Whether `/legends <subcommand>` collides with any built-in Hermes command or prefix rule, and whether returning a response from a command handler suppresses the LLM turn.
- If slash commands are not supported, what deterministic player-input hook Hermes provides instead.

### Where the Answer Plugs Into the Adapter
- `HostAdapter.register_command_handler(namespace, handler)` in `src/local_legends/hermes_adapter/contract.py`, called by `LocalLegendsSession.start()` to wire `LocalLegendsSession.handle_text_command(...)` in `src/local_legends/hermes_adapter/session.py`.

---

## H-04: LLM Tool / Function Calling Registration & Schema Enforcement

### What Local Legends Needs
The exact API for registering read-only and conversational LLM tools generated from `LLM_TOOL_SPECS` (9 tools: `local_legends_help`, `local_legends_status`, `local_legends_sheet`, `local_legends_party`, `local_legends_list_quests`, `local_legends_list_shop`, `local_legends_create_character`, `local_legends_switch_character`, `local_legends_accept_quest`), plus how tool invocations and return payloads are passed back and forth.

### Why
Local Legends enforces a strict zero-trust LLM boundary: authority actions (`complete_quest`, `buy_item`, `equip_item`, `unequip_slot`) and persistence actions are never exposed as tools, and every exposed tool uses a strict JSON Schema with `"additionalProperties": false`. We need to know whether Hermes validates tool arguments against the JSON Schema before calling our handler or passes raw model output straight through.

### What a Good Answer Looks Like
- Exact tool-registration API, required schema structure (OpenAI/JSON Schema/MCP/custom), and handler signature.
- How tool results (success and structured error hints) are serialized back to the LLM.
- Whether Hermes enforces `additionalProperties: false` and `required` fields prior to invoking the tool, or passes raw/malformed JSON/dicts directly to the plugin.
- Whether tools can be dynamically enabled/disabled or scoped to an active Local Legends session.

### Where the Answer Plugs Into the Adapter
- `HostAdapter.register_tools(tools)` in `src/local_legends/hermes_adapter/contract.py`, consuming `LLM_TOOL_SPECS` from `src/local_legends/hermes_adapter/tools.py` and invoking `LocalLegendsSession.handle_tool_call(tool_name, payload)` in `src/local_legends/hermes_adapter/session.py`.

---

## H-05: Persistent User-Data Directory Outside Plugin Code

### What Local Legends Needs
Whether Hermes provides a dedicated, update-safe persistent data directory per plugin (stored strictly outside the plugin code directory so plugin upgrades/reinstalls never delete `profile.json` or `profile.json.bak`).

### Why
Player saves must survive plugin updates. `storage/save_store.py` already resolves save paths in order: explicit path argument → `LOCAL_LEGENDS_SAVE_DIR` env var → OS-standard user-data directory (`%LOCALAPPDATA%\local-legends`, `~/Library/Application Support/local-legends`, or `${XDG_DATA_HOME:-~/.local/share}/local-legends`). If Hermes supplies an official per-plugin persistent data directory, we can pass it explicitly; otherwise `get_persistent_data_dir()` can return `None` and cleanly fall back to the OS user-data directory.

### What a Good Answer Looks Like
- Exact Hermes API/property/env var that returns a plugin's persistent data directory (if one exists).
- Confirmation of whether Hermes preserves that directory when a plugin is updated, reinstalled, or disabled/re-enabled.
- Confirmation of whether plugins have normal read/write permissions to that directory (and to OS user-data directories if Hermes provides none).

### Where the Answer Plugs Into the Adapter
- `HostAdapter.get_persistent_data_dir()` in `src/local_legends/hermes_adapter/contract.py`, read by `LocalLegendsSession.save_dir` in `src/local_legends/hermes_adapter/session.py` and passed as `save_dir` into `engine.dispatcher.dispatch(...)`.

---

## H-06: System Prompt / Sage Persona & State Snapshot Injection

### What Local Legends Needs
A way to inject Sage's system prompt and compact deterministic state snapshot (`sage.prompt.build_sage_context`, kept compact for modest local models) into the active LLM conversation, and to refresh that context whenever game state changes.

### Why
Sage (the Dungeon Master and local-LLM teacher) needs up-to-date authoritative state (active character, XP, gold, Profile Level, active/next quests) without bloating the context window of a 7B–14B local model, and without relying on stale chat history.

### What a Good Answer Looks Like
- Exact Hermes hook/API for setting, appending, or dynamically supplying system-prompt context on each turn (or activating a named mode/persona/session).
- Whether injected system context replaces or appends to Hermes' base system prompt.
- Whether the context can be updated dynamically mid-conversation after each tool call or slash command, or is static at session start only.
- Any character/token limits or formatting constraints Hermes places on plugin-injected prompt blocks.

### Where the Answer Plugs Into the Adapter
- `HostAdapter.set_system_prompt_context(context)` in `src/local_legends/hermes_adapter/contract.py`, called by `LocalLegendsSession._sync_sage_context(...)` in `src/local_legends/hermes_adapter/session.py` using `sage.prompt.build_sage_context(...)`.

---

## H-07: Host / Local Environment Inspection for Optional Automated Probes

### What Local Legends Needs
Information on whether Hermes allows plugins to run safe, read-only local checks (e.g., checking whether a local LLM harness like Ollama/LM Studio/llama.cpp is installed or listening on localhost) for optional `automated_probe` quest verification.

### Why
Local Legends already works 100% via `structured_evidence` and `player_attestation` with zero local probing required, so `H-07` is optional for V1. However, if Hermes provides a sanctioned, user-consented read-only probe API, we can wire optional `automated_probe` checks safely without bypassing any sandbox.

### What a Good Answer Looks Like
- Whether Hermes permits plugins to execute local subprocesses, inspect PATH/binaries, or query `127.0.0.1` HTTP endpoints — or whether plugins run in a restricted sandbox.
- If allowed, the sanctioned Hermes permission/consent API (if any) and timeout/security constraints.
- If disallowed, explicit confirmation so V1 keeps `automated_probe` disabled in the Phase B host adapter and relies on player-submitted `structured_evidence` and `player_attestation`.

### Where the Answer Plugs Into the Adapter
- Phase B host probe helper calling `LocalLegendsSession.handle_system_probe(quest_id, probe_result, origin=EventOrigin.SYSTEM_INTERNAL)` in `src/local_legends/hermes_adapter/session.py`.

---

## H-08: Distinguishing Direct Player Input from LLM Tool Calls (Security-Critical)

### What Local Legends Needs
A reliable, unforgeable mechanism in Hermes to distinguish **direct player-originated commands/confirmations** from **LLM-originated tool calls or model-generated text**.

### Why
This is a **hard security requirement**: the LLM must **never** submit quest evidence, confirm quest completion, spend gold, or equip/unequip gear on the player's behalf. In our adapter contract, `map_origin_to_caller_source` is strictly **default-deny**: any unknown or unprovable event origin maps to `"llm"`, which blocks all authority and persistence actions. If Hermes cannot cryptographically or architecturally prove direct player origin for a command, Phase B **must** gate authority actions via an alternative host-enforced confirmation mechanism before shipping.

### What a Good Answer Looks Like
- Whether Hermes' command/message hook fires **only** on direct user input (and cannot be invoked by the LLM or via a tool call).
- Exact metadata/event object fields or separate callback pipelines that prove an event came directly from the human user versus from the model.
- Whether the LLM can emit text (like `/legends confirm-quest ...`) that Hermes would accidentally re-parse as a user command.
- If Hermes cannot reliably separate user origin from LLM origin, what explicit interactive confirmation UI/prompt/modal or out-of-band confirmation API Hermes provides.

### Where the Answer Plugs Into the Adapter
- `HostAdapter.get_event_origin(raw_event)` and `map_origin_to_caller_source(...)` in `src/local_legends/hermes_adapter/contract.py`, enforced in `LocalLegendsSession.handle_text_command(...)` and `LocalLegendsSession.handle_system_probe(...)` in `src/local_legends/hermes_adapter/session.py`.

---

## H-09: Active Model Capabilities & Metadata

### What Local Legends Needs
Optional read-only visibility into the currently selected LLM in Hermes (model identifier, context window size, and whether native tool-calling is supported).

### Why
Local Legends is designed to work well on modest local models (e.g., 7B–14B quantized models) as well as larger models. Knowing whether the active model supports tool calling or has a small context window allows Phase B to choose concise mode or guide the player to `/legends ...` commands automatically when tool calling is unavailable.

### What a Good Answer Looks Like
- Exact Hermes API/property to read active model name, provider/backend, context length, and tool-calling capability flag (if exposed).
- Whether plugins receive a callback when the user switches models mid-session.
- If Hermes does not expose model metadata to plugins, explicit confirmation so Phase B defaults safely to the compact modest-model prompt contract.

### Where the Answer Plugs Into the Adapter
- Optional Phase B host adapter configuration feeding into `LocalLegendsSession` (`src/local_legends/hermes_adapter/session.py`) and `sage.prompt.build_sage_context(...)` (`src/local_legends/sage/prompt.py`).

---

## H-10: Direct Output Rendering, Streaming & LLM Error/Timeout Fallback

### What Local Legends Needs
The exact API for emitting deterministic plain-text / Markdown output directly to the player (including our `[Engine]` truth footer and deterministic fallback views when the LLM stalls, times out, returns empty output, or produces invalid tool calls).

### Why
Even when a local model misquotes numbers in role-play prose, hangs, or fails to produce valid JSON, the player must always see the authoritative `[Engine]` footer or complete deterministic MUD view without the session crashing or stalling.

### What a Good Answer Looks Like
- Exact API for sending direct text/Markdown messages from a plugin to the user chat UI (`emit_text` equivalent).
- Whether Hermes renders standard Markdown cleanly, strips or supports ANSI escape codes (Local Legends emits plain text / Markdown-safe output with zero ANSI by default).
- Exact hooks/callbacks for intercepting or post-processing an LLM response (to append `[Engine]` footers) and for catching LLM errors, timeouts, or malformed tool calls so the plugin can emit `sage.renderer.render_fallback_response(...)`.

### Where the Answer Plugs Into the Adapter
- `HostAdapter.emit_text(text)` in `src/local_legends/hermes_adapter/contract.py` and `LocalLegendsSession._compose_player_output(...)` in `src/local_legends/hermes_adapter/session.py`.
