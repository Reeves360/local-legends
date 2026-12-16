# Local Legends — Architectural & Design Decisions (DECISIONS.md)

This log tracks both **Settled Rules** (locked project constraints) and **Proposed Decisions** (design choices made for V1, open to user approval before coding begins).

---

## Summary Index

| ID | Topic | Status |
|---|---|---|
| ADR-001 | Modular Hexagonal Architecture (Hermes-Independent Core) | Settled + Approved Layout |
| ADR-002 | Engine Runtime Language (Python 3.11+, Stdlib-First Core) | Confirmed (`H-01`: Hermes `1.0.2` uses Python `>=3.11,<3.15`, runs 3.14); `H-02`–`H-10` Answered in `HERMES_API_ANSWERS.md` |
| ADR-003 | Linear-Step XP Curve (`BASE=100, STEP=10`) & 3 Gold/XP Economy | Provisional Tuning (`3g/XP` Settled) |
| ADR-004 | Profile-Scoped Story Quests, Repeatable Bounties & Content-Volume Risk | Provisional (Revisit Before Milestone 4) |
| ADR-005 | Three-Tier Deterministic Quest Verification (No LLM Evidence Submission) | Settled (`H-08` Verified in `HERMES_API_ANSWERS.md`; Phase B Wiring Pending) |
| ADR-006 | Zero-Trust LLM Boundary, Namespaced Commands & Modest-Model Resilience | Settled + Amended Design |
| ADR-007 | External Versioned JSON Save Store with Atomic Writes & Migrations | Settled + Proposed Design |
| ADR-008 | Party Resource Sharing, Provisional V1 Classes & Gold Sink | Provisional (`engine/balance.py`) |
| ADR-009 | `HostAdapter` Contract, Default-Deny Origin Mapping & M9 Phase A/A.5/B Wiring | Phase A, A.5 & B Implemented (`validate`/`doctor` Pass; Live Profile Smoke Pending) |

---

## ADR-001: Modular Hexagonal Architecture (Hermes-Independent Core)

- **Status:** Settled rule; proposed module layout
- **Context:** Local Legends must remain modular and independent of Hermes so future versions (new UIs, richer RPG mechanics, additional harnesses) can evolve without a rewrite. All balancing numbers must live in one clearly named module.
- **Decision:** Split the codebase into four strict layers with one-way dependencies:
  1. `engine/balance.py` — Single source of truth for all numeric tuning constants (XP curve, gold multiplier, party unlock interval, quest tier rewards, bounty caps, string limits).
  2. `engine/` — Pure, deterministic game logic (models, character creation, party management, XP/level math, quest registry & verifiers, inventory/shop, command dispatcher, validation). Zero Hermes imports, zero network calls, zero direct filesystem I/O (uses injected interfaces for clock, RNG, and storage).
  3. `storage/` — External save-file persistence, atomic writes, rolling backups, and sequential schema migrations. Depends on `engine/` models, never on Hermes.
  4. `sage/` — Prompt builder, compact state serializer, and deterministic MUD-style fallback text renderer. Depends on `engine/` read-only snapshots.
  5. `hermes_adapter/` — Thin integration glue translating Hermes hooks/tools/commands into calls against `engine/`, `storage/`, and `sage/`.
- **Consequences:**
  - The entire game can be built, exercised via a local CLI harness, and 100% unit/integration tested before Hermes APIs are wired up.
  - Replacing or upgrading the Hermes API only touches `hermes_adapter/`.
  - **Strict Export Boundary:** Any internal reward-awarding helper that takes an XP amount must stay private inside `engine/` and must **never** be exported to `hermes_adapter/` or exposed as an LLM tool.

---

## ADR-002: Engine Runtime Language (Python 3.11+, Stdlib-First Core)

- **Status:** Working assumption for the engine (`H-01`); `H-02` through `H-10` remain unverified
- **Context:** Python 3.11+ is confirmed as the working runtime assumption for building the pure engine. We still do not have access to the target PC or Hermes documentation, so `H-02` through `H-10` remain unverified and we must not invent Hermes APIs, manifest formats, command signatures, or data paths.
- **Decision:** Build the core engine and storage layers in **Python 3.11+ using only the standard library** (`dataclasses`, `enum`, `json`, `pathlib`, `re`, `typing`), with `pytest` configured in `pyproject.toml` as the test runner (`ruff` and `mypy` are not yet configured). Keep `hermes_adapter/` last until `H-02`–`H-10` are verified.
- **Why Stdlib-First:**
  - Zero third-party dependency friction for players installing a local plugin.
  - Clean separation ensures the engine remains portable even if Hermes integration details evolve.

---

## ADR-003: Linear-Step XP Curve (`BASE=100, STEP=10`) & 3 Gold/XP Economy

- **Status:** **Provisional (not settled)** for XP curve, quest tier rewards, and daily bounty cap; `3 gold per XP` and `25/50/75/100` party unlocks are Settled
- **Context:** We need an XP curve that:
  - Feels immediately rewarding on Quest #1 (no slow Level 1 slog).
  - Makes Profile Level 25 (first party unlock) achievable during a complete local-LLM fundamentals journey (~15–22 real quests).
  - Keeps Profile Levels 50, 75, and 100 achievable through meaningful ongoing local-LLM experimentation without runaway exponential walls.
  - Is transparent enough for players to understand without a spreadsheet.
- **Decision:** Adopt $\Delta\text{XP}(L) = 100 + 10(L - 1)$, giving cumulative XP $\text{XP}_{\text{cum}}(N) = 5(N - 1)(N + 18)$:
  - Level 1 → 2 costs `100 XP` (exactly one Tier 1 Spark quest).
  - Level 1 → 25 costs `5,160 XP` (~21 typical `250 XP` quests).
  - Recruiting a new party member at Lv 1 (which adds `+1` to Profile Level) and leveling them from Lv 1 → 25 adds `25` net Profile Levels for `5,160 XP`, reaching Profile Levels 25 / 50 / 75 / 100 at `5,160` / `10,320` / `15,480` / `20,640 XP` (~21 / 42 / 62 / 83 typical quests).
  - Solo-main grinding without party rotation remains possible (`5,160` / `16,660` / `34,410` / `58,410 XP`), creating a natural ~2.83× incentive to recruit and switch party members.
- **Alternatives Considered:**
  - *Flat XP per level (e.g., 200 XP/level):* Removes RPG escalation and removes any strategic reason to level newly unlocked party members.
  - *Exponential curve (e.g., $100 \times 1.15^L$):* Creates an impossible grind past Level 30 for a real-world educational quest set.
  - *Steeper linear step (`BASE=100, STEP=25`):* Pushes Level 25 to `9,300 XP` (~37 quests), which risks player fatigue before unlocking Party Member #2.
- **Consequences:** All provisional tuning constants (`XP_BASE = 100`, `XP_STEP = 10`, `QUEST_TIER_XP`, `MAX_DAILY_BOUNTIES`) alongside settled constants (`GOLD_PER_XP = 3`, `PARTY_UNLOCK_INTERVAL = 25`, `MAX_PARTY_SIZE = 5`) live exclusively in `engine/balance.py` so playtest retuning never requires touching game logic (note: changing curve constants after launch would require a save-level recalculation decision during migration).

---

## ADR-004: Profile-Scoped Story Quests, Expanded Catalog & Repeatable Bounties

- **Status:** Adopted for Milestone 4 (daily cap & UTC calendar-day boundary remain provisional)
- **Context:** Local Legends ties quests to real local-LLM tasks on the user's computer (e.g., installing a harness), while also supporting a party of up to 5 characters where only the active character earns XP.
- **Decision:**
  - **Expanded One-Time Core Catalog:** Ship **45 one-time profile-scoped quests** (9 per track across Forge, Models, Voice, Plugins, and Benchmarking) totaling **13,050 one-time XP** under provisional `balance.QUEST_TIER_XP`. Story quests alone cleanly surpass Profile Level 50 (`10,320 XP`) on the party-rotation path, so leveling later party members never depends solely on capped bounties.
  - **Retroactive Credit & Modest-Hardware Accessibility:** Direct quest completion without prior `accept_quest` is supported (while still enforcing prerequisites) so players with existing setups never need to reinstall, and every quest offers harness-agnostic, CPU-only, and offline-file paths.
  - **Repeatable Lab Bounties:** 4 repeatable templates (`150 XP`, provisional) requiring a normalized `target_key` (trimmed, casefolded, internal whitespace collapsed) deduplicated per bounty template, plus a provisional daily cap (`MAX_DAILY_BOUNTIES = 5` in `engine/balance.py`) counted per **UTC calendar day** (`YYYY-MM-DD`, provisional timezone boundary).
- **Rationale:** Prevents trivial alt-farming while providing deep, harness-agnostic one-time local-LLM content well past Profile Level 50 and treating bounties as bonus experimentation XP.

---

## ADR-005: Three-Tier Deterministic Quest Verification (No LLM Evidence Submission)

- **Status:** Amended Requirement (`H-08` remains an open requirement, not a solved problem)
- **Context:** Real local-LLM tasks vary wildly across Windows, macOS, and Linux, and we do not yet know whether Hermes grants plugins local shell/filesystem inspection rights (`H-07`) or can distinguish player-originated input from LLM tool calls (`H-08`). Relying on the LLM to grade quests or submit evidence violates deterministic state ownership.
- **Decision:**
  - Quest completion requires **player-originated** evidence or confirmation, or a deterministic automated probe:
    1. `automated_probe` (when Hermes/host provides safe read-only checks).
    2. `structured_evidence` (player-originated submission of concrete command output or benchmark metrics, validated by deterministic parsers).
    3. `player_attestation` (explicit player-originated confirmation command for unverifiable sensory/platform steps like hearing local TTS output).
  - **Hard Rule:** **The LLM must never submit quest evidence on the player's behalf.**
  - **Open Requirement (`H-08`):** If Hermes cannot reliably distinguish player-originated input from LLM tool calls, the Hermes adapter **must gate quest completion some other way** (e.g., an out-of-band confirmation token, explicit host UI prompt, or CLI confirmation flow). This is recorded as an **open requirement, not a solved problem**, to resolve once `H-08` is verified.
- **Consequences:** Works reliably on any OS and inside strict sandboxes, without ever handing quest-completion or evidence-submission authority to the LLM.

---

## ADR-006: Zero-Trust LLM Boundary, Dispatcher Caller-Source Matrix & Namespaced Commands

- **Status:** Settled rule + Milestone 7 implementation (`H-03` & `H-08` remain open for Milestone 9)
- **Context:** Modest local models (7B–14B quantized) frequently hallucinate extra JSON keys, invent IDs, miscalculate arithmetic, or lose track of state in long conversations. Additionally, bare slash commands like `/status` or `/help` risk colliding with Hermes' own built-in commands until `H-03` is verified.
- **Decision:**
  - **Single Dispatch Boundary (`engine/dispatcher.py` + `engine/validation.py`):** `dispatch(profile, action, payload, caller_source)` is the sole entry point for the future Hermes adapter, LLM tools, and text command parser. Every action uses an exact key allowlist, recursively rejects forbidden keys (`xp`, `gold`, `level`, `lifetime_xp`, `unlocked_slots`, `completed_quests`, `bypass_verification`, `force`, `price`, `caller_source`, etc.) at any nesting depth, and wraps mutating actions in a deep-copy transactional snapshot so ANY failed dispatch leaves `profile` byte-for-byte unchanged.
  - **Dispatcher-Enforced Caller-Source Matrix:**
    - Read-only (`help`, `status`, `sheet`, `party`, `list_quests`, `list_shop`): `player`, `llm`, `system`
    - Conversational (`create_character`, `switch_character`, `accept_quest`): `player`, `llm` (`system` rejected)
    - Authority (`complete_quest` via `structured_evidence`/`player_attestation`, `buy_item`, `equip_item`, `unequip_slot`): **`player` only** (`llm`, `system` rejected)
    - Automated probe (`complete_quest` via `automated_probe`): **`system` only** (`llm`, `player` rejected)
    - Persistence (`save_profile`, `load_profile`, `recover_backup`): **`player`, `system` only** (`llm` rejected)
  - **Adapter Trust Boundary & Open Requirement (`H-08`):** `caller_source` is asserted by the host/adapter layer calling `dispatch(...)`. **Proving player origin inside Hermes (`H-08`) remains an open requirement for Milestone 9, not a solved problem** — if Hermes cannot distinguish direct player input from LLM tool calls, the Milestone 9 adapter must gate player-only authority actions some other way.
  - **Namespaced Deterministic Commands (`engine/commands.py`):** All player MUD commands stay namespaced under `balance.COMMAND_NAMESPACE` (`/legends help`, `status`, `sheet`, `party`, `create`, `switch`, `quests`, `accept`, `verify`, `confirm-quest`, `shop`, `buy`, `equip`, `unequip`, `save`, `load`, `recover`) until `H-03` is verified. `/legends help` is generated directly from the parser's single `COMMAND_SPECS` registry, and `execute_command` always routes through `dispatch(..., caller_source="player")`.
  - **Sage Prompt Contract & Modest-Model Fallback (`sage/prompt.py`, `sage/renderer.py`):**
    - `build_state_snapshot` produces a strictly read-only, deterministic snapshot under a hard `1,200`-character budget (even in the worst case of 5 max-length characters and 45 completed quests), never including evidence text, save paths, or secrets.
    - `build_sage_system_prompt` states strict non-authority rules, teaches harness-agnostically (Ollama, LM Studio, llama.cpp, CPU/offline friendly), and generates its command list directly from `engine.commands.COMMAND_SPECS` so it cannot drift and never invents Hermes APIs.
    - `sage/renderer.py` renders plain-text/Markdown-safe (zero ANSI) MUD views, authoritative `[Engine]` footers strictly from `ActionResult` data, and self-contained fallback responses when a modest local model fails or is bypassed.
    - **Provisional Budgets:** Snapshot (`MAX_SNAPSHOT_CHARS = 1200`) and persona prompt (`MAX_PERSONA_PROMPT_CHARS = 1800`) character budgets are **provisional** pending modest-model playtesting in Milestone 10.
  - **Any internal reward-awarding helper that takes an XP amount must never be exported to `hermes_adapter/` or exposed as an LLM tool.**
- **Consequences:** Playable end-to-end with zero LLM via namespaced text commands, collision-safe with Hermes' own commands, and hardened against malformed or adversarial LLM payloads.

---

## ADR-007: External Versioned JSON Save Store with Atomic Writes & Migrations

- **Status:** Settled rule + Milestone 6 implementation (`H-05` remains unverified)
- **Context:** Saves must survive plugin updates and support future schema changes safely without corrupting player progress. Because `H-05` is still unverified, we must not invent a Hermes-specific data directory path.
- **Decision:**
  - **Save Path Resolution Order (`storage/save_store.py`):**
    1. Explicit path argument (`explicit_dir`) — the future `hermes_adapter/` may pass a verified Hermes data directory here once `H-05` is answered.
    2. `LOCAL_LEGENDS_SAVE_DIR` environment variable.
    3. OS-standard user-data directory (`%LOCALAPPDATA%\local-legends` on Windows, `~/Library/Application Support/local-legends` on macOS, `${XDG_DATA_HOME:-~/.local/share}/local-legends` on Linux) — always outside the plugin/package tree.
  - **Deterministic Atomic Writes & Rolling Backups:** Serialize UTF-8 JSON with sorted keys and a trailing newline to a temp file in the same directory, `flush()` + `os.fsync()`, close handle (Windows-safe), preserve the previous valid `profile.json` as `profile.json.bak`, then atomically `os.replace` onto `profile.json`.
  - **Safe Load & Explicit Recovery:** Missing saves return a structured `NO_SAVE_FOUND` result without creating files on disk. Corrupt/invalid JSON or schema failures leave `profile.json` byte-for-byte untouched with zero silent overwrite or silent auto-recovery; restoring `profile.json.bak` requires an explicit `recover_from_backup()` call.
  - **Derived-Field Reconciliation on Load:** Character `level` is always reconciled from `xp`, and `unlocked_slots` is always reconciled from derived party levels (never trusting tampered stored values).
  - **Sequential Pure Migrations (`storage/migrations.py`):** Pure `dict -> dict` step functions (`v1 -> v2 -> v3 ...`) with automatic timestamped pre-migration backups (`backups/profile.v{N}.{ts}.bak`), post-migration model validation, rollback to backup on any failure, and rejection of `schema_version > CURRENT_SCHEMA_VERSION` without modifying disk.
- **Alternatives Considered:** SQLite — heavier migration ergonomics for a tiny single-player solo save (<100 KB), whereas versioned JSON is zero-dependency, trivially diffable in tests, and easy for a player to back up manually.

---

## ADR-008: Party Resource Sharing, Provisional V1 Classes, Gear Effects & Quartermaster Shop

- **Status:** Settled V1 rules (buy-only, unique single-holder items, unboosted gold, player-only shop actions); provisional tuning (`engine/balance.py`)
- **Context:** Players earn `3 gold per base XP`, so V1 needs a deterministic Quartermaster shop and gear system with clear shared vs. per-character boundaries, player-only spending, and zero gold compounding or stacking exploits.
- **Decision:**
  - **V1 Is Buy-Only (Settled):** No selling or refunds in V1.
  - **Unique Single-Holder Items (Settled):** All 24 V1 Quartermaster items (6 per slot across `weapon`, `trinket`, `cloak`, `title`; prices `300 g` to `18,000 g`) are unique (`quantity = 1` in shared `profile.inventory`, cannot buy duplicates: `ALREADY_OWNED`) and may be equipped by **at most one** party member at a time (`ITEM_EQUIPPED_BY_OTHER`).
  - **Shared vs. Per-Character:** `profile.gold` and `profile.inventory` are shared across the party; `character.equipped` (`weapon`, `trinket`, `cloak`, `title`) is per-character, and gear XP bonuses apply strictly from the **active character's** equipped items.
  - **Player-Only Spending & Gear Actions:** `buy_item`, `equip_item`, and `unequip_slot` strictly require `caller_source == "player"` (`"llm"` and `"system"` rejected with zero state mutation); `list_shop` stays readable by any caller.
  - **Provisional Gear XP Bonus & Non-Compounding Gold:** Provisional rarity prices (`common: 300g`, `uncommon: 900g`, `rare: 2,400g`, `epic: 5,400g`, `legendary: 10,500g`, `mythic: 18,000g`), rarity XP bonuses (`0% / 2% / 5% / 8% / 10% / 12%`), and hard cap (`MAX_EQUIPPED_XP_BONUS_PCT = 25%`) live exclusively in `engine/balance.py` pending playtesting. Bonus XP uses exact integer floor division (`bonus_xp = (base_xp * bonus_pct) // 100`, `effective_xp = base_xp + bonus_xp`). **Gold does NOT compound:** `gold_awarded = base_xp * GOLD_PER_XP` always, and completion records/events explicitly record `base_xp`, `bonus_xp`, `effective_xp`, and `gold_awarded`.
  - **Provisional V1 Classes (Not Settled):** 6 provisional classes (`artificer`, `scholar`, `bard`, `ranger`, `sentinel`, `alchemist`) stored exclusively in `engine/balance.py`.

---

## ADR-009: Provisional `HostAdapter` Contract, Default-Deny Origin Mapping & Milestone 9 Phase A/B Split

- **Status:** Milestone 9 Phase A & Phase B complete and live smoke-tested (`SMOKE_TEST.md`)
- **Context:** We want to prove end-to-end host wiring, LLM tool-surface isolation, auto-save durability, and plugin-update safety before having access to the target PC's Hermes installation — without inventing a single Hermes manifest format, registration hook, tool API, prompt-injection mechanism, or persistent data path.
- **Decision:**
  - **Split Milestone 9 into Phase A and Phase B:**
    - **Phase A (Complete locally, awaiting approval):** Provisional host-agnostic `HostAdapter` protocol (`hermes_adapter/contract.py`), generated LLM tool surface (`hermes_adapter/tools.py`), thin `LocalLegendsSession` glue (`hermes_adapter/session.py`), in-memory `FakeHermesHost` integration/update tests (`tests/adapter/`), and copy-paste verification checklist (`HERMES_API_QUESTIONS.md`).
    - **Phase B (Blocked on `HERMES_API_QUESTIONS.md`):** Real Hermes manifest, entry point, and concrete `HostAdapter` implementation wired to verified Hermes APIs.
  - **Default-Deny Origin Mapping:** `map_origin_to_caller_source` maps only provable `EventOrigin.DIRECT_PLAYER -> "player"` and `EventOrigin.SYSTEM_INTERNAL -> "system"`. `EventOrigin.LLM_TOOL_CALL`, `EventOrigin.UNKNOWN`, or any unrecognized value maps to `"llm"` (least-privileged caller source), guaranteeing authority actions (`complete_quest` via evidence/attestation, `buy_item`, `equip_item`, `unequip_slot`) and persistence actions can never run on an ambiguous host event.
  - **Generated Non-Authority LLM Tool Surface:** `LLM_TOOL_SPECS` is generated directly from `engine.dispatcher.ACTION_ALLOWED_CALLERS` and `engine.validation.ACTION_SCHEMAS` where `"llm"` is allowed — exposing only the 9 read-only and conversational actions with `additionalProperties: false`, zero authority/persistence actions, and zero forbidden keys (`xp`, `gold`, `level`, `price`, etc.).
  - **Thin Adapter Delegation Rule:** `hermes_adapter/` contains zero game rules, prices, XP math, or quest logic and delegates strictly to `engine.dispatcher`, `engine.commands`, and `sage.{prompt,renderer}` (enforced by AST architecture tests in `tests/unit/test_architecture_boundaries.py`).
- **Consequences:** All host-integration contracts and security boundaries are verified under automated tests right now, while Phase B stays cleanly isolated behind `HostAdapter` once `H-02`–`H-10` are answered.

---

## ADR-010: Deterministic Party HP Decay, Activity Reset, Recovery Potions & Schema v2 Migration

- **Status:** Settled rules implemented (2026-12-16); numeric HP constants provisional in `engine/balance.py`
- **Context:** Local Legends rewards regular engagement with the player's local LLM stack while keeping all game state strictly deterministic and outside LLM authority.
- **Decision:**
  - **Pure Clock-Injected HP Engine (`engine/health.py`):** Zero wall-clock reads anywhere in `engine/health.py`. Decay is computed strictly from stored `profile.last_activity` + explicitly injected `now` (`datetime` from `clock()`): `-10%` of `MAX_CHARACTER_HP` per full `24h` interval of inactivity across the **entire party** (active and benched). `last_activity` advances by exact full intervals consumed so re-checks are idempotent and partial hours carry forward.
  - **Whole-Party Reset on Local-LLM Activity:** Any verified local-LLM interaction resets the entire party to `100%` HP via the system-only dispatcher action `record_activity` (`caller_source == "system"`). The adapter triggers `record_activity` on `pre_llm_call` chat turns and on successful progression `/legends` commands; read-only views (`/legends status`, `/legends sheet`, `/legends party`) and `/legends heal` compute decay without auto-resetting so decayed HP bars and partial potion heals remain visible and usable.
  - **Tired (`<= 40%`) & Fainted (`0 HP`) Guards:** Fainted characters cannot be active (`switch_active_character` -> `CHARACTER_FAINTED`) and cannot earn XP (`_award_quest_reward` -> `NO_ACTIVE_CHARACTER` / `CHARACTER_FAINTED`). When the active character faints, `profile.active_character_id` clears to `None` with an `ACTIVE_CHARACTER_FAINTED` prompt to switch or revive.
  - **Recovery Potion (`item_recovery_potion`, `+40%` Max HP):** Added as a stackable consumable (`slot="consumable"`, `unique=False`, provisional `150g`, max stack `99`) alongside the unchanged 24 unique gear items. `use_potion` (`/legends heal [character_id]`) is strictly player-caller only; **zero new LLM tools** are exposed (still the exact 9 read-only/conversational tools).
  - **Schema v2 & Real `v1 -> v2` Migration (`storage/migrations.py`):** Bumped `CURRENT_SCHEMA_VERSION = 2` (`character.hp` + `profile.last_activity`). Registered `migrate_v1_to_v2` on `DEFAULT_MIGRATION_REGISTRY` initializing existing characters to full HP (`100`) and `last_activity = migration_timestamp` (zero retroactive decay on existing saves such as Rowan's).
- **Provisional Tuning Constants (`engine/balance.py`):** `MAX_CHARACTER_HP = 100`, `HP_DECAY_INTERVAL_HOURS = 24`, `HP_DECAY_PCT_PER_INTERVAL = 10`, `HP_TIRED_THRESHOLD_PCT = 40`, `POTION_HEAL_PCT = 40`, `POTION_PRICE = 150`, `POTION_MAX_STACK = 99`.

---

## Open Questions Requiring User / Hermes Verification

1. **Hermes Integration (`H-02` through `H-10`) — Phase B Complete, Live Smoke-Tested & `GAP-01` Resolved (`SMOKE_TEST.md`):** All 9 open questions (`H-02`–`H-10`) plus runtime compatibility (`H-01`: Hermes `1.0.2`+ requires Python `>=3.11,<3.15` and runs Python 3.14) were verified in `HERMES_API_ANSWERS.md`. On Windows, Hermes's default active `HERMES_HOME` is `%LOCALAPPDATA%\hermes` (`%LOCALAPPDATA%\hermes`, per `hermes_constants.py:76-80`), not `~/.hermes`. Installing into `%LOCALAPPDATA%\hermes\plugins\local-legends\`, running `hermes plugins validate` (`safe`, exit 0), `hermes plugins doctor --ci` (`9 tool(s), 2 hook(s)`, exit 0), `hermes plugins enable local-legends`, and completing live smoke test steps `a`–`h` (`SMOKE_TEST.md`) all passed. The `transform_llm_output` tool-turn correlation bug (`tools/calls.py:316-324` passes `session_id`/`task_id`, not `turn_id`, to plugin tool handlers while `agent/turn_finalizer.py:562-563` passes both `session_id` and `turn_id`) was fixed in `hermes_adapter/plugin.py` with `session_id` primary correlation, single-use consumption, `pre_llm_call` stale clearing, `turn_id` guard, TTL expiry, and fail-open safety — and live-verified on 2026-12-16 (tool turn appends `[Engine]` footer; immediate same-session non-game turn produces zero footer and zero withholding).
2. **Provisional Playtest Tuning (`engine/balance.py`, `sage/prompt.py`, `hermes_adapter/session.py`):** Live Ollama playtests across two distinct modest model families — `qwen3:8b` (8.2B Q4_K_M, CPU-offloaded, 4/4 tools, 0 retries; `playtest-runs/qwen3-8b/transcript.jsonl`) and `gemma4:e4b` (7.5B Q4_K_M, GPU-resident, 4/4 tools after 1 self-corrected retry, `637.89 ms` avg latency; `playtest-runs/gemma4-e4b/transcript.jsonl`) — both completed cleanly at `1,842` combined prompt chars (`--reasoning-effort none --max-tokens 512`). Provisional XP curve (`XP_BASE`, `XP_STEP`), quest tier rewards, daily bounty cap & UTC calendar-day boundary, shop prices/bonuses (`ITEM_RARITY_PRICES`, `ITEM_RARITY_XP_BONUS_PCT`, `MAX_EQUIPPED_XP_BONUS_PCT`), HP decay & potion constants (`MAX_CHARACTER_HP`, `HP_DECAY_INTERVAL_HOURS`, `HP_DECAY_PCT_PER_INTERVAL`, `HP_TIRED_THRESHOLD_PCT`, `POTION_HEAL_PCT`, `POTION_PRICE`), the 6 proposed classes, and text budgets (`MAX_SNAPSHOT_CHARS = 1200`, `MAX_PERSONA_PROMPT_CHARS = 1800`, `MAX_COMBINED_PROMPT_CHARS = 3000`, `MAX_NARRATION_CHARS = 1200`) remain provisional until broader multi-model (Llama/Mistral/3B–4B) and extended playtesting.
3. **Software License (Settled — MIT):** Steven Reeves chose the **MIT License** on 2026-12-12 (`Copyright (c) 2026 Steven Reeves`). `LICENSE`, `pyproject.toml`, `plugin.yaml`, and `README.md` are now synced.
