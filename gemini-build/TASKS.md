# Local Legends — Implementation Plan & Milestones (TASKS.md)

**Build Strategy:** Pure deterministic game engine and full automated test suite FIRST; Hermes plugin adapter LAST (after Hermes API open questions H-01–H-10 are verified). Every milestone below is small, self-contained, and ships with its own passing test suite before advancing.

---

## Milestone 0: Project Scaffold & Runtime Confirmation *(Complete — Verified)*
*Working assumption (`H-01`): Python 3.11+ for the pure engine; `H-02`–`H-10` remain unverified.*

- **Task 0.1 — Initialize Package Layout & Test Runner** *(Complete)*
  - Create modular directory structure: `src/local_legends/{engine,storage,sage,hermes_adapter}/` and `tests/`.
  - Configure test runner (`pytest` in `pyproject.toml`) and automated AST import-boundary tests verifying `engine/` never imports `hermes_adapter/`, `storage/`, or `sage/`.
  - *Tooling note:* `ruff` and `mypy` are **not yet configured** (only `pytest` is currently configured; static lint/type-checking tools may be added in a later tooling pass).
  - **Done when:** Test suite runs and passes cleanly in < 1 second.

---

## Milestone 1: Balance Config & Core Domain Models *(Complete — Verified)*
- **Task 1.1 — Create Single Balance Constants Module (`engine/balance.py`)**
  - Define all balancing and constraint constants in one place:
    - `XP_BASE = 100`, `XP_STEP = 10`, `GOLD_PER_XP = 3`
    - `MAX_PARTY_SIZE = 5`, `PARTY_UNLOCK_INTERVAL = 25`
    - `QUEST_TIER_XP = {"tier_1": 100, "tier_2": 250, "tier_3": 450, "bounty": 150}`
    - `MAX_DAILY_BOUNTIES = 5`
    - `ALLOWED_ANCESTRIES` (exact 11 settled values), `ALLOWED_CLASSES`, `APPEARANCE_FIELDS` (exact 7 fields), field length caps, and `CURRENT_SCHEMA_VERSION = 1`.
  - **Done when:** All constants are immutable and covered by sanity-check tests.

- **Task 1.2 — Implement Core Domain Models (`engine/models.py`)**
  - Define typed structures for `Appearance`, `Character`, `InventoryEntry`, `ActiveQuest`, `CompletedQuestRecord`, `BountyRecord`, `Profile`, `EngineEvent`, and `ActionResult`.
  - Implement strict serialization (`to_dict` / `from_dict`) with zero side effects.
  - **Done when:** Unit tests verify round-trip serialization and reject missing/malformed fields.

---

## Milestone 2: Character Creation & Party Management Engine *(Complete — Verified)*
- **Task 2.1 — Character Creation Wizard, Suggestions & Randomizer (`engine/character.py`)**
  - Implement deterministic character builder supporting `name`, `class`, `gender`, `ancestry` (exact 11), and `appearance` (`height`, `build`, `skin`, `hair`, `eyes`, `makeup`, `facial_hair`).
  - Provide curated suggestions per field, per-field `skip`, per-field `randomize`, and full-character `randomize` using an injectable RNG (`rng` parameter for deterministic testing).
  - Enforce name uniqueness within party (case-insensitive) and string sanitization.
  - **Done when:** Tests cover all 11 ancestries, all 7 appearance fields, skip, seeded randomize, suggestions, and invalid input rejection.

- **Task 2.2 — Party Roster, Active Switching & Unlock Rules (`engine/party.py`)**
  - Implement `profile_level(profile)`, `unlocked_slots_for_profile(profile)`, `can_recruit(profile)`, `add_character(profile, character)`, and `switch_active_character(profile, character_id)`.
  - Enforce max party of 5, unlock thresholds at Profile Levels 25, 50, 75, 100, and new recruits starting at Level 1 (`xp = 0`).
  - **Done when:** Tests verify slot locking/unlocking, deferred recruitment, Profile Level `+1` bump upon recruiting a Level 1 member, and active character switching.

---

## Milestone 3: XP Curve, Gold Economy & Leveling Engine *(Complete — Verified)*
- **Task 3.1 — Pure XP & Leveling Math (`engine/progression.py`)**
  - Implement `xp_for_next_level(level)`, `cumulative_xp_for_level(level)`, `level_for_xp(xp)` (exact closed-form formula via `math.isqrt`, no loop), and `xp_progress_in_current_level(xp)`.
  - Implement `_award_quest_reward(profile, xp_amount)` strictly as a private engine helper (never exported in any `__all__`, never imported by `hermes_adapter/`, never exposed as an LLM tool) that:
    - Credits `xp_amount` **only** to `active_character` (inactive party members untouched).
    - Reconciles stored `level` against `level_for_xp(xp)` if they disagree (XP-derived level always wins).
    - Credits `xp_amount * balance.GOLD_PER_XP` gold to the profile wallet.
    - Updates `lifetime_xp`, derives new character level (handling multi-level jumps), recomputes `profile_level` and derived `unlocked_slots`, and emits structured `REWARD_AWARDED`, `LEVEL_RECONCILED` (when applicable), `LEVEL_UP`, and `PARTY_SLOT_UNLOCKED` events.
  - **Done when:** Unit tests verify exact curve values at Levels 1, 2, 5, 10, 25, 50, 75, 100, exact `3 gold per XP` conversion, active-only XP routing, reconciliation, invalid-input rejection with zero state mutation, and party unlock triggers at Profile Levels 25, 50, 75, and 100.

---

## Milestone 4: Quest Registry & Deterministic Verification Engine *(Complete — Verified)*
- **Task 4.1 — Static V1 Quest Catalog (`engine/quests_data.py`)**
  - Author expanded V1 real local-LLM quest catalog across the 5 core tracks (Forge/Harness, Models & Quantization, Voice STT/TTS, Plugins & Tools, Benchmarking & Tuning): **45 one-time core quests** (9 per track, totaling **13,050 one-time XP**, cleanly passing Profile Level 50 on the party-rotation path without bounties) plus **4 repeatable Lab Bounty templates**.
  - Harness-agnostic, modest-hardware accessible (CPU-only and offline WAV audio paths), retroactive-credit friendly, and zero invented Hermes APIs.
  - **Done when:** Registry validation tests confirm zero broken prerequisite references, zero duplicate IDs, acyclic graph, valid tracks/tiers/verification modes, and Profile Level 25/50 pacing.

- **Task 4.2 — Quest Lifecycle & Deterministic Verifiers (`engine/quests.py`, `engine/verifiers.py`)**
  - Implement `get_available_quests(profile)`, `accept_quest(profile, quest_id)`, and `complete_quest(profile, quest_id, ...)` (supporting direct retroactive completion without prior accept while still enforcing prerequisites).
  - Implement deterministic validators for `structured_evidence` (7 schemas with documented bounds, extra-key/bool/control-char/NaN/range guards), `automated_probe` (`caller_source == "system"`), and `player_attestation` (`caller_source == "player"`). Reject `caller_source == "llm"` across **every** verification mode.
  - Enforce one-time quest idempotency, repeatable bounty `target_key` normalization/deduplication, and provisional UTC calendar-day `MAX_DAILY_BOUNTIES` via injectable clock.
  - **Done when:** Tests cover every verification mode, caller-source guard, prerequisite check, duplicate prevention, bounty target dedupe, UTC daily cap reset, and zero state mutation on failure.

---

## Milestone 5: Inventory, Quartermaster Shop & Gear System *(Complete — Verified with Fixes)*
- **Task 5.1 — Static Item Catalog, Shop & Deterministic Gear Effects (`engine/items.py`, `engine/shop.py`, `engine/balance.py`, `engine/progression.py`)**
  - Define **24 unique thematic V1 gear items** (6 each across `weapon`, `trinket`, `cloak`, `title`; prices `300 g` to `18,000 g`) with all prices (`ITEM_RARITY_PRICES`), XP bonuses (`ITEM_RARITY_XP_BONUS_PCT`), and bonus cap (`MAX_EQUIPPED_XP_BONUS_PCT = 25%`) centralized in `engine/balance.py`.
  - Implement `list_shop(profile)` (readable by any caller) and player-only `buy_item`, `equip_item`, `unequip_slot` (`caller_source == "player"` required; `"llm"` and `"system"` rejected with zero mutation; V1 is buy-only with no selling/refunds).
  - Integrate active-character gear XP bonuses into `progression.py` (integer floor rounding, capped at `25%`, unequipping fully removes effect, **gold calculated strictly on base quest XP — no gold compounding**, completion records & events report `base_xp`, `bonus_xp`, `effective_xp`, and `gold_awarded`).
  - **Done when:** Tests verify 24-item catalog, player-only spending, unboosted gold on geared completions, single-holder exclusivity, cap & anti-tamper defenses, and full profile JSON round-trip.

---

## Milestone 6: External Save Store, Atomic Writes & Migration Pipeline *(Complete — Verified)*
- **Task 6.1 — External Save Path & Atomic JSON Repository (`storage/save_store.py`)**
  - Implement save path resolution (`explicit_dir` → `LOCAL_LEGENDS_SAVE_DIR` → OS user-data dir: Windows `%LOCALAPPDATA%`, macOS `Application Support`, Linux `XDG_DATA_HOME` / `~/.local/share`), strictly outside plugin/package code (`H-05` remains unverified; future adapter may pass explicit path).
  - Implement Windows-safe deterministic atomic save (UTF-8 JSON, sorted keys, trailing newline; temp file in same dir + `flush` + `fsync` + `os.replace`) with rolling `profile.json.bak`.
  - Implement safe `load_profile` (structured `NO_SAVE_FOUND` without creating files; corrupt/invalid saves untouched; derived `level` and `unlocked_slots` always reconciled from XP/party levels) and explicit opt-in `recover_from_backup`.
  - **Done when:** Tests verify OS path fallbacks, package-tree isolation, round-trip fidelity, rolling backup, simulated crash durability, corruption protection, explicit recovery, and tampered-save reconciliation.

- **Task 6.2 — Schema Versioning & Sequential Migration Pipeline (`storage/migrations.py`)**
  - Implement pure-function `MigrationRegistry` (`v1 -> v2 -> v3 ...`) with timestamped pre-migration backups (`backups/profile.v{N}.{ts}.bak`), post-migration `Profile.from_dict` validation, rollback on failure, and `schema_version > CURRENT_SCHEMA_VERSION` rejection without touching disk.
  - **Done when:** Synthetic `v1 -> v2` and `v1 -> v2 -> v3` tests verify backup creation, sequential execution, failure rollback, and future-version rejection (without inventing a real v2 schema).

---

## Milestone 7: Command Router & Zero-Trust Validation Boundary *(Complete — Verified)*
- **Task 7.1 — Strict Boundary Validator & Action Dispatcher (`engine/dispatcher.py`, `engine/validation.py`)**
  - Implement single dispatch entry point `dispatch(profile, action, payload, caller_source)` enforcing allowlisted actions, exact per-action schemas, recursive forbidden-key rejection (`xp`, `gold`, `level`, `price`, `caller_source`, etc. at any nesting depth), concise self-correcting hints for modest local models, full dispatcher-level caller-source authorization matrix, and deep-copy transactional rollback on any failure/exception.
  - Uses `storage.save_store` strictly through its public `save_profile`/`load_profile`/`recover_from_backup` interface.
  - **Done when:** Adversarial test suite confirms 100% rejection of invalid/injected LLM payloads and transactional rollback leaves `profile` byte-for-byte unchanged.

- **Task 7.2 — Namespaced Deterministic MUD Text Command Parser (`engine/commands.py`)**
  - Parse namespaced `/legends` commands (`help`, `status`, `sheet`, `party`, `create`, `switch`, `quests`, `accept`, `verify`, `confirm-quest`, `shop`, `buy`, `equip`, `unequip`, `save`, `load`, `recover`) with quoted-string support, typo closest-match suggestions, single-registry `/legends help` generation, and strict routing through `dispatch(..., caller_source="player")`.
  - **Done when:** End-to-end zero-LLM smoke test plays from character creation through quest verification, shopping, saving/reloading, unlocking Party Slot 2 at Profile Level 25, recruiting Character 2, and switching active character.

---

## Milestone 8: Sage Prompt Contract & Modest-Model Fallback Layer *(Complete — Verified)*
- **Task 8.1 — Compact State Serializer & Sage System Prompt (`sage/prompt.py`)**
  - Build deterministic read-only state snapshot generator with a hard `MAX_SNAPSHOT_CHARS = 1200` budget (provisional pending Milestone 10 modest-model playtesting), clean empty-party onboarding, and zero leaks of evidence text, save paths, or secrets.
  - Author concise harness-agnostic Sage persona prompt with strict non-authority rules and commands generated directly from `engine.commands.COMMAND_SPECS` (zero invented Hermes APIs).
  - **Done when:** Worst-case snapshot tests (5 characters with 40-char names, 45 completed quests, 5 daily bounties, 4 mythic equipped items) stay strictly under 1,200 characters and prompt commands stay 1:1 synced with `COMMAND_SPECS`.

- **Task 8.2 — Deterministic MUD Views, `[Engine]` Footer & Narration Fallback (`sage/renderer.py`)**
  - Render plain-text / Markdown-safe (no ANSI codes) MUD views (`status`, `sheet`, `party`, `quests`, `shop`, `help`), authoritative `[Engine]` footer strictly from `ActionResult` data (showing `base + gear` XP breakdown, unboosted gold, level-ups, and slot unlocks), and complete self-contained fallback responses with next-command suggestions.
  - **Done when:** Golden tests verify every view across empty party, mid-game, and full party with long names and large numbers, with zero profile mutation.

---

## Milestone 9: Hermes Plugin Adapter & Host Integration *(Split into Phase A & Phase B)*

### Phase A — Adapter Contract, Tool Surface, Session Glue & Fake Host *(Complete — Verified)*
- **Task 9A.1 — Provisional `HostAdapter` Protocol & Default-Deny Origin Mapping (`hermes_adapter/contract.py`)**
  - Define minimal provisional `HostAdapter` protocol (`register_command_handler`, `register_tools`, `set_system_prompt_context`, `get_persistent_data_dir`, `get_event_origin`, `emit_text`) with every method marked provisional pending `H-02`–`H-10`.
  - Enforce default-deny `map_origin_to_caller_source` mapping `EventOrigin.UNKNOWN` (and any unprovable origin) to `"llm"`, preventing authority/persistence execution on ambiguous events.
- **Task 9A.2 — Generated LLM Tool Surface (`hermes_adapter/tools.py`)**
  - Generate strict JSON Schemas (`additionalProperties: false`) directly from `engine.dispatcher.ACTION_ALLOWED_CALLERS` and `engine.validation.ACTION_SCHEMAS`.
  - Expose **only** the 9 read-only & conversational actions; exclude all authority (`complete_quest`, `buy_item`, `equip_item`, `unequip_slot`) and persistence (`save_profile`, `load_profile`, `recover_backup`) actions and scan schemas for zero forbidden fields.
- **Task 9A.3 — Thin Session Glue & `FakeHermesHost` Integration Suite (`hermes_adapter/session.py`, `tests/adapter/`)**
  - Own one loaded `Profile`, delegate strictly through `engine.dispatcher.dispatch`, auto-save only after successful state-changing actions (never after failures), compose narration + deterministic view + `[Engine]` footer with clean fallback, and verify end-to-end flows + simulated plugin-directory replacement against `FakeHermesHost`.
  - Enforce thin-adapter delegation via AST architecture boundary test.
- **Task 9A.4 — Hermes Verification Checklist (`HERMES_API_QUESTIONS.md`)**
  - Document `H-02`–`H-10` in a copy-paste-ready checklist with zero guessed answers.
  - **Done when:** All unit, integration, simulated plugin-update, and thin-adapter boundary tests pass cleanly against `FakeHermesHost`.

### Phase A.5 — Hermes API Research (`HERMES_API_ANSWERS.md`) *(Complete — Verified)*
- **Task 9A.5 — Ground-Truth Verification of `H-02`–`H-10` Against Local Hermes `1.0.2` Source**
  - Inspected local Hermes `1.0.2` source (`%LOCALAPPDATA%\hermes\hermes-agent`, commit `750c82d8c6ea29fe0d431cd71d4baef86692eb64`, Python 3.14 / `requires-python >=3.11,<3.15`) and cross-checked official Nous Research docs (`https://hermes-agent.nousresearch.com/docs`).
  - Answered all 9 open questions (`H-02`–`H-10`) with exact file:line citations and copied source snippets in `HERMES_API_ANSWERS.md` (**9 ANSWERED, 0 UNVERIFIED**), including confirming `H-08` (architectural separation between pre-LLM `/legends` `ctx.register_command` and LLM `ctx.register_tool`, with `ctx.inject_message` setting `allow_gateway_control=False`), `H-05` (`plugin_data_dir("local-legends")`), `H-06` (`register_system_prompt_section` + `pre_llm_call`), and `H-10` (`transform_llm_output(..., hold_stream=True)`).

### Phase B — Real Hermes Manifest, Host Wiring & Real-Profile Live Smoke Test *(Complete — Verified)*
- **Task 9B.1 — Real Hermes `1.0.2` Plugin Manifest, Entry Point & Host Wiring (`plugin.yaml`, `__init__.py`, `hermes_adapter/plugin.py`, `pyproject.toml`)**
  - Added `plugin.yaml` (`manifest_version: 2`, `name: local-legends`, `kind: standalone`, `version: "0.2.0"`, `license: MIT`, `requires_hermes: ">=1.0.0"`, exact 9 `provides_tools`, exact 2 `provides_hooks`), root `__init__.py::register(ctx)`, `src/local_legends/hermes_adapter/plugin.py`, and `pyproject.toml` `[project.entry-points."hermes_agent.plugins"]`.
  - Wired `ctx.register_command("legends", ...)` (`DIRECT_PLAYER`, never prints, exception-safe), `ctx.register_tool(...)` for exact 9 `LLM_TOOL_SPECS` (`toolset="local_legends"`, JSON string responses, `LLM_TOOL_CALL`, zero authority/persistence tools), uncached per-operation `plugin_data_dir("local-legends")` with `LOCAL_LEGENDS_SAVE_DIR` override, `ctx.register_system_prompt_section("local-legends.sage-persona", ..., max_chars=2000)`, `pre_llm_call`, `transform_llm_output(..., hold_stream=True)` (never raises, returns `None` on non-game turns), and `ctx.on_unload`.
  - Verified with fake-ctx tests (`tests/adapter/test_hermes_plugin_wiring.py`), full `pytest` suite (`258 passed`), `hermes plugins validate` (`exit 0`, `security scan — safe`, `plugins.isolation: host` compatible), and `hermes plugins doctor --ci` (`exit 0`, `9 tool(s), 2 hook(s)`).
- **Task 9B.2 — MIT License Sync & Real-Profile Enable + Live Smoke Test (`LICENSE`, `SMOKE_TEST.md`)**
  - Added root `LICENSE` (`MIT`, `Copyright (c) 2026 Steven Reeves`), synced `pyproject.toml`, `README.md`, `DECISIONS.md`, and closed `ACCEPTANCE.md` `GAP-06`.
  - Backed up `%LOCALAPPDATA%\hermes\config.yaml` (active Windows `HERMES_HOME` per `hermes_constants.py:76-80`), installed into `%LOCALAPPDATA%\hermes\plugins\local-legends\`, ran `validate`, `doctor --ci`, and `hermes plugins enable local-legends`, and passed all 8 live smoke steps `a`–`h` (`SMOKE_TEST.md`), including geared `[Engine]` footer with unboosted gold, negative LLM authority test (`profile.json` untouched), non-game chat pass-through, Sage persona + live snapshot, and persistence across `hermes gateway restart`.
  - Fixed and live-verified `transform_llm_output` footer correlation (`hermes_adapter/plugin.py`): correlated tool outcomes primarily on `session_id` (matching Hermes `tools/calls.py:316-324`, `tools/registry.py:1028-1035`, `agent/turn_finalizer.py:562-563`, and `agent/turn_context.py:980-992`), with single-use consumption, `pre_llm_call` stale clearing, `turn_id` mismatch guard, TTL expiry, and fail-open error handling; added regression test (`259 passed`) and verified live tool-turn footer + same-session non-game zero-leak (`SMOKE_TEST.md`, `ACCEPTANCE.md` `GAP-01` resolved).

---

## Milestone 10: Modest Local-Model Compatibility & V1 Acceptance Pass *(Split into Phase A & Phase B)*

### Phase A — Simulated Modest-Model QA, Standalone CLI & Acceptance Prep *(Complete — Verified)*
- **Task 10A.1 — Deterministic Simulated Modest-Model QA Harness (`tests/qa/test_modest_model_qa.py`)**
  - Test malformed JSON, missing/extra keys, hallucinated quest/item/character IDs, forbidden `xp`/`gold`/`level` fields, wrong types, empty/oversized narration (`MAX_NARRATION_CHARS` fallback), and false-claim narration with zero state mutation, short self-correction hints, and `[Engine]` footer integrity.
  - Run a deterministic scripted imperfect small-model playthrough completing onboarding, first quest, first purchase/equip, and save/reload.
  - Assert combined persona + worst-case snapshot size fits `MAX_COMBINED_PROMPT_CHARS` (`3,000` chars) for 7B–8B models.
- **Task 10A.2 — Standalone Text CLI (`src/local_legends/cli.py`, `src/local_legends/__main__.py`)**
  - Provide `python -m local_legends` delegating strictly to `LocalLegendsSession`, `engine.commands`, and `sage.renderer` with `--save-dir` / `LOCAL_LEGENDS_SAVE_DIR` / OS user-data resolution, clean `exit`, and safe EOF/Ctrl-C/`BrokenPipeError` handling.
- **Task 10A.3 — Acceptance & Release Prep (`ACCEPTANCE.md`, `CHANGELOG.md`, `README.md`, `pyproject.toml` `0.2.0`)**
  - Map every `TESTING.md` / `SPEC.md` requirement to passing tests, document honest `UNVERIFIED` gaps, note licensing as an open decision in `DECISIONS.md`, and verify fresh temp-copy packaging and `python -m local_legends --help`.
  - **Done when:** Full `pytest` suite passes cleanly including simulated QA, CLI, packaging, and thin-CLI boundary tests.

### Phase B — Live Modest-Model Playtest Harness *(Complete — Verified)*
- **Task 10B.1 — Opt-In Local OpenAI-Compatible Playtest Harness (`scripts/playtest_local_model.py`, `PLAYTEST.md`, `tests/qa/test_playtest_harness.py`)**
  - Stdlib-only script talking to Ollama / LM Studio / llama.cpp `/v1/chat/completions` with no API key required or stored, exposing only the 9 LLM tools from `hermes_adapter/tools.py`, running quest verification as a direct player command, writing per-turn JSONL transcripts and isolated saves, and handling network/timeout/non-JSON errors cleanly without tracebacks.
  - Verified in CI against an in-process fake HTTP server simulating plain-text replies, malformed tool arguments, hallucinated tools, authority-tool attempts, timeouts, and non-JSON responses.

### Phase C — Live Modest-Model Playtest Run & Fixes *(Complete — Verified)*
- **Task 10C.1 — Real Local-Model Playtest (`qwen3:8b` on Ollama `0.40.21`) & Harness Fixes**
  - Live Run #1 (`qwen3:8b`, default unbounded thinking on CPU while `qwen4-35b-a3b:latest` held 13.6 GB VRAM) completed 3/3 tool calls cleanly before timing out at 180s on `shop_browse`, revealing thinking-token overhead, missing `retries_used` / `usage` telemetry, and stale default `isolated_save` persistence across re-runs.
  - Added `--reasoning-effort`, `--max-tokens`, `retries_used` + `usage`/`reasoning_chars` telemetry, clean `isolated_save` reset on re-runs, clarified `shop_browse` prompt, and added regression tests (zero game-rule or zero-trust weakening).
  - Live Run #2 (`qwen3:8b`, `--reasoning-effort none --max-tokens 512 --timeout 180`): **`Scenario completed: YES`**, 4/4 tool calls succeeded, 0 failed, 0 malformed, 0 retries (`playtest-runs/qwen3-8b/transcript.jsonl`).

### Phase D — Second Model Family Playtest (`gemma4:e4b`) *(Complete — Verified)*
- **Task 10D.1 — Non-Qwen Family Verification (`gemma4:e4b`, 7.5B Q4_K_M on Ollama `0.40.21`)**
  - Live Run #1 revealed a tool-schema clarity gap (`list_shop`, `list_quests`, and `sheet` did not document that optional filter fields can be omitted with `{}`), causing `gemma4:e4b` to ask the player for a `slot` instead of calling `local_legends_list_shop({})`. Fixed in `hermes_adapter/tools.py` with regression test `test_optional_filter_tool_schemas_explicitly_document_omit_behavior`.
  - Live Run #2 verified `local_legends_list_shop({})` immediately (`24 Quartermaster item(s)`) and revealed a harness bug: `scripts/playtest_local_model.py` rebuilt `build_sage_context(session.profile)` instead of forwarding `host.latest_system_prompt`, stripping `[LAST ENGINE RESULT] OK (QUEST_COMPLETED)` after the player's direct `verify` command. Fixed in `scripts/playtest_local_model.py` with regression test in `tests/qa/test_playtest_harness.py`.
  - Live Run #3 (`gemma4:e4b`, GPU-resident, identical settings to Phase C): **`Scenario completed: YES`**, 6 turns (`1` retry used after `gemma4:e4b` self-corrected an `EXTRA_FIELDS_NOT_ALLOWED` extra key using the concise engine hint), `4 succeeded / 1 failed`, `637.89 ms` avg latency (`playtest-runs/gemma4-e4b/transcript.jsonl`).
  - **Remaining unverified items:** Other model families/sizes (3B–4B, Llama/Mistral), LM Studio / `llama-server` live runs, live `hermes plugins update` test, and provisional playtest balance retuning.

---

## Milestone 11: HP Decay System, Recovery Potions & Schema v2 Migration *(Complete — Verified)*
- **Task 11.1 — Pure Clock-Injected HP Engine & Schema v2 Migration (`engine/health.py`, `engine/balance.py`, `engine/models.py`, `storage/migrations.py`, `storage/save_store.py`)**
  - Added provisional HP/potion constants in `engine/balance.py` (`MAX_CHARACTER_HP = 100`, `HP_DECAY_INTERVAL_HOURS = 24`, `HP_DECAY_PCT_PER_INTERVAL = 10`, `HP_TIRED_THRESHOLD_PCT = 40`, `POTION_HEAL_PCT = 40`, `POTION_PRICE = 150`) and bumped `CURRENT_SCHEMA_VERSION = 2`.
  - Built pure `engine/health.py` (AST-verified zero wall-clock reads): `-10%` per full 24h across the whole party (including benched), tired (`<=40%`) & fainted (`0 HP`) states, fainted guard on `switch_active_character` and `_award_quest_reward`, and system-only `record_activity` resetting the entire party to 100% HP.
  - Registered `migrate_v1_to_v2` on `DEFAULT_MIGRATION_REGISTRY` initializing existing characters to full HP and `last_activity = migration_timestamp` (zero retroactive decay on existing saves).
- **Task 11.2 — Recovery Potion, Renderer HP Bars, Snapshot & Adapter Activity Wiring (`engine/items.py`, `engine/shop.py`, `engine/dispatcher.py`, `engine/commands.py`, `sage/{renderer,prompt}.py`, `hermes_adapter/{session,plugin}.py`)**
  - Added stackable consumable `item_recovery_potion` (`+40%` max HP, capped at max, player-caller only via `/legends heal [character_id]`), zero new LLM tools (exact 9 tools preserved).
  - Rendered HP bars and `[TIRED]`/`[FAINTED]` markers in `status`, `sheet`, `party`, and Sage snapshot (within `1,200`-char budget), plus `[Engine]` decay and activity-reset footers.
  - Wired `pre_llm_call` and active `/legends` commands in the adapter to dispatch `record_activity` with `caller_source="system"`.
  - Verified with `tests/unit/test_hp_decay.py` (`275` total tests green), real-profile reinstall, `hermes plugins validate` + `doctor --ci`, and live `/legends status` verifying Rowan's v1 save migrated cleanly to v2 with `100/100 HP`.
