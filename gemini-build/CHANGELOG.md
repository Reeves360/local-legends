# Changelog

All notable changes to **Local Legends** are documented in this file.

## [0.2.0] — Pre-Hermes Release Prep (Milestones 0–9 Phase A & Milestone 10 Phase A)

### Added
- **Milestone 0 — Project Scaffold & Architecture Boundaries:** Stdlib-only Python 3.11+ modular package layout (`engine/`, `storage/`, `sage/`, `hermes_adapter/`), `pytest` configuration, and AST import-boundary tests.
- **Milestone 1 — Balance Config & Strict Domain Models:** Single provisional/settled constants module (`engine/balance.py`) and strict serializable models (`engine/models.py`) rejecting unknown fields, invalid types, and control characters.
- **Milestone 2 — Character Creation & Party Management:** Deterministic character builder (`engine/character.py`) supporting all 11 settled ancestries, 6 provisional classes, 7 appearance fields, suggestions, skip, and seeded randomize; party management (`engine/party.py`) deriving Profile Level and `25/50/75/100` slot unlocks (max party 5).
- **Milestone 3 — XP Curve, Gold Economy & Leveling:** Closed-form `level_for_xp` math (`engine/progression.py`), `3 gold per XP`, active-character-only XP routing, multi-level jumps, slot-unlock events, XP-derived level reconciliation, and non-exported private `_award_quest_reward` helper.
- **Milestone 4 — Quest Registry & Deterministic Verification:** 45 harness-agnostic, modest-hardware-friendly one-time core quests (9 per track, 13,050 total one-time XP) plus 4 repeatable Lab Bounties (`engine/quests_data.py`), deterministic evidence/probe/attestation verifiers (`engine/verifiers.py`), quest lifecycle (`engine/quests.py`), target-key deduplication, UTC daily cap, and strict LLM-completion rejection.
- **Milestone 5 — Quartermaster Shop & Gear System:** 24 unique single-holder items (6 per slot, `300g`–`18,000g`) in `engine/items.py`, buy-only player-only `engine/shop.py`, capped (`<= 25%`) active-character XP bonus with strictly unboosted gold (`gold = base_xp * 3`).
- **Milestone 6 — External Save Store & Schema Migrations:** Update-safe external save path resolution (`storage/save_store.py`), Windows-safe atomic writes with rolling `profile.json.bak`, safe load with derived-field reconciliation, explicit opt-in backup recovery, and sequential pure-function migration pipeline with pre-migration backups and rollback (`storage/migrations.py`).
- **Milestone 7 — Zero-Trust Dispatcher & `/legends` Command Parser:** Single `dispatch(profile, action, payload, caller_source)` boundary with recursive forbidden-key rejection, dispatcher-level caller-source matrix, transactional deep-copy rollback (`engine/validation.py`, `engine/dispatcher.py`), namespaced `/legends` command parser (`engine/commands.py`), and end-to-end zero-LLM smoke test reaching Party Slot 2.
- **Milestone 8 — Sage Prompt Contract & Modest-Model Fallback Layer:** Read-only `< 1,200`-char state snapshot and registry-synced harness-agnostic Sage persona prompt (`sage/prompt.py`), plus plain-text/Markdown-safe MUD views, authoritative `[Engine]` footers, and self-contained fallback renderer (`sage/renderer.py`).
- **Milestone 9 Phase A — Provisional Host Adapter Contract & Fake Host:** Provisional `HostAdapter` protocol and default-deny `EventOrigin` mapping (`hermes_adapter/contract.py`), generated 9-tool non-authority LLM tool surface (`hermes_adapter/tools.py`), thin `LocalLegendsSession` glue (`hermes_adapter/session.py`), `FakeHermesHost` integration + simulated plugin-update suite (`tests/adapter/`), and copy-paste verification checklist (`HERMES_API_QUESTIONS.md`).
- **Milestone 10 Phase A — Modest-Model QA Harness, Standalone CLI & Acceptance Prep:**
  - Deterministic offline simulated small-model QA harness (`tests/qa/test_modest_model_qa.py`) with runaway-narration fallback guard (`MAX_NARRATION_CHARS`) and combined prompt budget (`MAX_COMBINED_PROMPT_CHARS = 3000`).
  - Standalone text CLI (`src/local_legends/cli.py`, `src/local_legends/__main__.py`) runnable via `python -m local_legends` with `--save-dir` / `LOCAL_LEGENDS_SAVE_DIR`, clean `exit`/EOF/Ctrl-C handling, and scripted CLI + fresh-copy packaging tests (`tests/qa/test_cli_and_packaging.py`).
  - V1 acceptance matrix (`ACCEPTANCE.md`) with explicit `UNVERIFIED` gaps for Milestone 9 Phase B (real Hermes wiring) and live modest-model playtesting.

## [0.1.0] — Initial Project Foundation & Engine Scaffold
- Initial specification (`SPEC.md`), architectural decisions (`DECISIONS.md`), milestone plan (`TASKS.md`), test plan (`TESTING.md`), and Milestone 0 package scaffold.
