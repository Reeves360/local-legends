# Local Legends

> **Guided RPG MUD for Local LLMs — learn local LLMs while you play. The computer is your dungeon.**

**Local Legends** is a text-first, solo, guided RPG/MUD that teaches you how to install, configure, benchmark, and master local Large Language Models on your own computer.

Create an adventurer, complete real local-LLM setup quests across 5 tracks (Forge/Harness, Models & Quantization, Voice STT/TTS, Plugins & Tools, Benchmarking & Tuning), earn XP, gold (`3 gold per base XP`), levels, and Quartermaster gear, and unlock a full party of up to 5 adventurers at Profile Levels 25, 50, 75, and 100.

> **Hermes Integration Status:** Milestone 9 Phase B (**Hermes `1.0.2`+ plugin wiring**) is implemented, enabled in a real Hermes profile, and **live smoke-tested** (`SMOKE_TEST.md`, steps `a`–`h` plus post-fix `transform_llm_output` live verification all passing: `/legends` commands, geared `[Engine]` footer with unboosted gold, LLM tool-turn `[Engine]` footer with same-session zero-leak, negative LLM authority check, non-game chat pass-through, Sage persona + live snapshot, and save persistence across `hermes gateway restart`). Licensed under **MIT** (`LICENSE`). You can also play standalone via the local CLI below.

---

## Project Status (`v0.2.0`)

- **Milestone 0 (Scaffold & Import-Boundary Tests):** Complete (verified)
- **Milestone 1 (`engine/balance.py` & `engine/models.py`):** Complete (verified)
- **Milestone 2 (`engine/character.py` & `engine/party.py`):** Complete (verified)
- **Milestone 3 (`engine/progression.py` — XP Curve, Gold Economy & Leveling):** Complete (verified)
- **Milestone 4 (`engine/quests_data.py`, `engine/verifiers.py`, `engine/quests.py` — 45 Core Quests, 4 Bounties & Deterministic Verification):** Complete (verified)
- **Milestone 5 (`engine/items.py`, `engine/shop.py` — 24-Item Quartermaster Shop, Player-Only Spending & Unboosted Gold):** Complete (verified)
- **Milestone 6 (`storage/save_store.py`, `storage/migrations.py` — External Save Store, Atomic Writes & Migrations):** Complete (verified)
- **Milestone 7 (`engine/validation.py`, `engine/dispatcher.py`, `engine/commands.py` — Zero-Trust Dispatcher & `/legends` Command Parser):** Complete (verified)
- **Milestone 8 (`sage/prompt.py`, `sage/renderer.py` — Sage Prompt Contract, Compact Snapshot & Deterministic Fallback Views):** Complete (verified)
- **Milestone 9 — Phase A (`hermes_adapter/{contract,tools,session}.py`, `tests/adapter/`, `HERMES_API_QUESTIONS.md`):** Complete (verified)
- **Milestone 9 — Phase A.5 (`HERMES_API_ANSWERS.md` — Ground-Truth Hermes `1.0.2` API Research):** Complete (verified; 9/9 answered)
- **Milestone 9 — Phase B (`plugin.yaml`, `__init__.py`, `hermes_adapter/plugin.py`, `pyproject.toml` entry point):** Complete (verified — `hermes plugins validate`, `doctor --ci`, real-profile enable, live smoke test `SMOKE_TEST.md` steps `a`–`h`, and `transform_llm_output` `session_id` footer correlation fix all passed live)
- **Milestone 10 — Phase A (Modest-Model QA Harness, Standalone CLI & Acceptance Prep):** Complete (verified)
- **Milestone 10 — Phase B (Live Modest-Model Playtest Harness & `PLAYTEST.md`):** Complete (verified)
- **Milestone 10 — Phase C (Live Ollama `qwen3:8b` Playtest Run & Harness Fixes):** Complete (verified)
- **Milestone 10 — Phase D (Second Model Family Live Playtest — Ollama `gemma4:e4b`):** Complete (verified; `gemma4:e4b` 7.5B Q4_K_M GPU-resident passed with `Scenario completed: YES`, 4 succeeded / 1 self-corrected retry, `637.89 ms` avg latency; Llama/Mistral/3B–4B classes & in-Hermes live playtest remain `UNVERIFIED`)
- **Milestone 11 (HP Decay System, Recovery Potions & Schema v2 Migration):** Complete (verified — per-character HP bars, whole-party `-10%`/24h decay, full-party activity reset via `pre_llm_call`/commands, tired/fainted guards, player-only `+40%` Recovery Potion `/legends heal`, real `v1 -> v2` save migration with zero retroactive decay; `275` automated tests green + live real-profile check)

---

## Installing as a Hermes Plugin (Hermes `1.0.2`+)

Requires **Hermes `>=1.0.0`** (verified against `1.0.2`, Python `>=3.11,<3.15`, zero third-party dependencies).

### Option A: Directory Plugin (Copy or Symlink into `<HERMES_HOME>/plugins/local-legends/`)

**Windows PowerShell** *(Hermes `1.0.2` defaults to `%LOCALAPPDATA%\hermes` on Windows per `hermes_constants.py:76-80`):*
```powershell
# Copy (or use New-Item -ItemType SymbolicLink -Path "$env:LOCALAPPDATA\hermes\plugins\local-legends" -Target "<path-to-repo>")
Copy-Item -Recurse -Force "<path-to-repo>" "$env:LOCALAPPDATA\hermes\plugins\local-legends"
hermes plugins enable local-legends
```

**macOS / Linux:**
```bash
# Symlink (or cp -r "<path-to-repo>" ~/.hermes/plugins/local-legends)
ln -s "<path-to-repo>" ~/.hermes/plugins/local-legends
hermes plugins enable local-legends
```

### Option B: Python Entry Point (`hermes_agent.plugins`)
`pyproject.toml` also declares `[project.entry-points."hermes_agent.plugins"]` (`local-legends = "local_legends.hermes_adapter.plugin:register"`) for environments where the package is installed directly into Hermes's Python environment.

### Persistent Saves & Verification
- Inside Hermes, saves are stored per Hermes profile via `plugins.plugin_storage.plugin_data_dir("local-legends")` at `<HERMES_HOME>/plugin-data/local-legends/` (outside plugin code, surviving `hermes plugins update`/`remove`). Setting `LOCAL_LEGENDS_SAVE_DIR` overrides this path.
- Validate the plugin in isolation before enabling:
  ```powershell
  hermes plugins validate <path-to-repo>
  hermes plugins doctor <path-to-repo> --ci
  ```
- In-session player commands use `/legends` (start with `/legends help`). Only the 9 read-only/conversational actions are exposed as LLM tools (`local_legends_*`); authority actions (`verify`, `confirm-quest`, `buy`, `equip`, `unequip`) run strictly via direct `/legends` slash commands.

---

## Running the Standalone Text CLI

Requires **Python 3.11+** (zero third-party runtime dependencies).

### Run directly from the repository (Windows PowerShell)
```powershell
$env:PYTHONPATH = "src"
python -m local_legends
```

### Run directly from the repository (macOS / Linux)
```bash
PYTHONPATH=src python3 -m local_legends
```

### Useful CLI options
- Show help: `python -m local_legends --help`
- Show version: `python -m local_legends --version`
- Override save directory (useful for testing without touching your default user-data save):
  ```powershell
  python -m local_legends --save-dir .\my-test-save
  ```
- Or set `LOCAL_LEGENDS_SAVE_DIR` in your environment. By default, saves are written to your OS user-data directory (`%LOCALAPPDATA%\local-legends` on Windows, `~/Library/Application Support/local-legends` on macOS, `${XDG_DATA_HOME:-~/.local/share}/local-legends` on Linux) — never inside the package directory.
- Inside the CLI, type `/legends help` to see all commands, or `exit` / `quit` (or Ctrl-C / EOF) to leave cleanly.

---

## Running the Automated Test Suite

Using `pytest` (Python 3.11+):
```powershell
pytest
```
Or with `uv` (offline-compatible):
```powershell
uv run --no-project --python 3.11 --offline --with pytest --link-mode=copy pytest
```

---

## Project Layout

```text
local-legends-gemini-build/
├── LICENSE                         # MIT License (Copyright (c) 2026 Steven Reeves)
├── plugin.yaml                     # Hermes 1.0.2 manifest v2 (standalone, 9 tools, 2 hooks, MIT)
├── __init__.py                     # Thin Hermes directory-plugin entry point (`register(ctx)`)
├── pyproject.toml                  # Package metadata (v0.2.0, MIT, Python >=3.11, stdlib-only, entry point)
├── README.md                       # Project overview, Hermes install, CLI & test quickstart
├── SPEC.md                         # Full V1 product & technical specification
├── DECISIONS.md                    # Architectural Decision Records (ADR-001..ADR-009) & open decisions
├── TASKS.md                        # Milestone implementation plan
├── TESTING.md                      # Test strategy and coverage matrix
├── ACCEPTANCE.md                   # V1 acceptance checklist & explicit UNVERIFIED gaps
├── SMOKE_TEST.md                   # Real-profile Hermes 1.0.2 live smoke test transcript (steps a–h)
├── CHANGELOG.md                    # Version history
├── HERMES_API_QUESTIONS.md         # Copy-paste H-02..H-10 checklist for real Hermes inspection
├── HERMES_API_ANSWERS.md           # Ground-truth Hermes 1.0.2 API research answers (9/9 answered)
├── PLAYTEST.md                     # Guide for live 7B-8B playtesting against Ollama / LM Studio
├── scripts/
│   └── playtest_local_model.py     # Opt-in stdlib-only local OpenAI-compatible playtest harness
├── src/local_legends/
│   ├── __init__.py                 # Package version
│   ├── __main__.py                 # `python -m local_legends` entry point
│   ├── cli.py                      # Thin standalone interactive text CLI
│   ├── engine/                     # Pure, Hermes-independent deterministic core
│   │   ├── balance.py              # Single source of truth for all numeric/tuning constants
│   │   ├── models.py               # Strict serializable domain models
│   │   ├── character.py            # Character creation, suggestions, skip & seeded randomizer
│   │   ├── party.py                # Party roster, active switching & derived 25/50/75/100 slots
│   │   ├── health.py               # Pure clock-injected HP decay, tired/fainted & activity reset
│   │   ├── progression.py          # Closed-form XP curve, leveling & private reward helper
│   │   ├── quests_data.py          # 45 one-time core quests + 4 repeatable Lab Bounties
│   │   ├── verifiers.py            # Deterministic evidence, probe & attestation validators
│   │   ├── quests.py               # Quest lifecycle, target-key dedupe & UTC daily cap
│   │   ├── items.py                # 24 unique Quartermaster items + Recovery Potion consumable
│   │   ├── shop.py                 # Buy-only, player-only shop, gear equip & potion healing
│   │   ├── validation.py           # Strict boundary schemas & recursive forbidden-key rejection
│   │   ├── dispatcher.py           # Single zero-trust dispatch() entry point + rollback
│   │   └── commands.py             # Namespaced `/legends` deterministic command parser
│   ├── storage/                    # External versioned persistence (outside package code)
│   │   ├── save_store.py           # OS user-data path resolution, atomic writes & recovery
│   │   └── migrations.py           # Sequential pure-function schema migrations & rollback
│   ├── sage/                       # Read-only prompt contract & deterministic MUD renderer
│   │   ├── prompt.py               # Compact snapshot (<1,200c) & harness-agnostic Sage persona
│   │   └── renderer.py             # Plain-text MUD views, [Engine] footer & fallback output
│   └── hermes_adapter/             # Thin Hermes 1.0.2 host adapter (Phase A & Phase B)
│       ├── contract.py             # HostAdapter protocol & default-deny EventOrigin
│       ├── tools.py                # Generated 9-tool non-authority LLM tool surface
│       ├── session.py              # Thin LocalLegendsSession glue & narration safety guard
│       └── plugin.py               # Real Hermes 1.0.2 ctx wiring (`register(ctx)`, hooks, tools, `/legends`)
└── tests/
    ├── unit/                       # Core engine, storage, sage & AST boundary tests
    ├── integration/                # End-to-end zero-LLM smoke test (through Party Slot 2)
    ├── adapter/                    # FakeHermesHost contract, tool-surface & plugin-update tests
    └── qa/                         # Simulated modest-model QA harness, CLI & packaging tests
```

---

## Documentation Index

| File | Purpose |
|---|---|
| `SPEC.md` | Full V1 product & technical specification: player experience, features/non-goals, character & party model, exact XP curve & pacing math, quest structure & verification, Sage's role, external save schema & migrations, Hermes open questions, and invalid LLM output handling. |
| `DECISIONS.md` | Architectural Decision Records (ADRs) documenting settled rules (including MIT license), provisional tuning choices, trade-offs, and open decisions. |
| `TASKS.md` | Independently testable implementation milestones from Milestone 0 through Milestone 10 Phase A–D and Real-Profile Smoke Test. |
| `TESTING.md` | Complete verification strategy and test matrix. |
| `ACCEPTANCE.md` | V1 acceptance checklist mapping every requirement to passing tests and listing honest `UNVERIFIED`/`PARTIAL` gaps. |
| `SMOKE_TEST.md` | Verbatim transcript of the real-profile Hermes `1.0.2` live smoke test (steps `a`–`h`), backup paths, and validation output. |
| `CHANGELOG.md` | Summary of changes across versions. |
| `HERMES_API_QUESTIONS.md` | Copy-paste verification checklist for Hermes open questions `H-02`–`H-10`. |
| `HERMES_API_ANSWERS.md` | Ground-truth Hermes `1.0.2` API research answers (`H-02`–`H-10`, 9/9 answered). |
| `PLAYTEST.md` | How to run `scripts/playtest_local_model.py` against Ollama / LM Studio with a modest 7B–8B model and interpret transcript metrics. |

---

## License

Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Steven Reeves`).

---

## Core Design Principles

1. **Deterministic Code Owns Game State:** XP, gold, levels, inventory, character state, quest completion, and saves are 100% deterministic. No tool or public function ever accepts an `xp`, `gold`, `level`, or `price` value from the LLM.
2. **Modest Local Models First:** Compact persona + snapshot context (`<= 3,000` chars combined), strict `additionalProperties: false` non-authority tool schemas, deterministic `[Engine]` status footers, full `/legends` text-command playability, and automatic fallback when narration is empty, oversized, or fails.
3. **Hermes-Independent Core Engine:** All game logic lives in a pure, stdlib-only engine with zero Hermes imports and all tuning constants in `engine/balance.py`.
4. **Update-Safe External Saves:** Player progress lives strictly outside the plugin directory as versioned JSON with atomic writes, rolling backups, and forward schema migrations.
5. **Solo, Text-First V1:** Focused purely on an accessible solo learning MUD — no leaderboards, guilds, hosted profiles, generated art, multiplayer, or 2D client in V1.
