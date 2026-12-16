# Local Legends — Product & Technical Specification (V1)

> **Guided RPG MUD for Local LLMs — learn local LLMs while you play. The computer is your dungeon.**

**Status:** Draft v1.0 (Foundation & Plan — awaiting approval before implementation)  
**Scope:** V1 — Text-first, solo, guided RPG/MUD Hermes plugin

---

## 1. Overview & Vision

**Local Legends** turns setting up, configuring, and mastering local Large Language Models (LLMs) into a text-first, solo RPG/MUD adventure. Instead of reading scattered docs and dry checklists, the player creates an adventurer, partners with **Sage** (a Dungeon Master-style mentor), and completes real local-LLM tasks on their own computer to earn XP, gold, levels, gear, and additional party members.

### Core Architectural Principle
**Deterministic code is the sole authority for all game state.**  
The LLM powers Sage's narration, teaching, troubleshooting, and quest recommendations, but it never decides XP, gold, levels, inventory, character stats, quest completion, or save files. No tool, command, or engine function may ever accept an `xp`, `gold`, or `level` value from the LLM.

---

## 2. Player Experience

### 2.1 First-Run Onboarding Loop
1. **Awakening in the Terminal:** Player launches Local Legends inside Hermes. If no save file exists in the external user-data directory, the engine initiates a guided text-first character creation flow narrated by Sage.
2. **Guided Character Creation:** Sage walks the player through choosing a name, class, gender, ancestry, and appearance details. At every step, the player receives curated suggestions and may **choose**, **enter custom text** (where allowed), **skip**, or **randomize** (individually or all-at-once).
3. **Entering the Dungeon (Your Computer):** Once the first adventurer is created at Level 1 (Profile Level 1), Sage introduces the starting hub (*The Local Forge*) and suggests the opening quest chain (hardware recon → install a local LLM harness → choose and download a model → run first local inference).
4. **Core Adventure Loop:**
   - Talk to Sage in natural language *or* issue fast namespaced MUD-style deterministic commands (e.g., `/legends status`, `/legends quests`, `/legends sheet`, `/legends party`, `/legends switch`, `/legends shop`, `/legends equip`, `/legends verify`). Slash commands remain namespaced under `/legends ...` until Hermes command routing (`H-03`) is verified, to avoid colliding with Hermes' own commands.
   - Accept a real local-LLM quest. Sage explains concepts, hardware trade-offs (RAM/VRAM, quantization), and step-by-step setup in-character without hiding real technical accuracy.
   - Perform the real task on the machine.
   - Submit player-originated verification evidence or confirmation (or trigger a deterministic automated probe). The LLM must never submit quest evidence on the player's behalf.
   - The deterministic engine validates the quest, awards exact XP and gold (`3 gold per XP`), computes level-ups, checks party-slot unlocks, saves atomically to disk, and returns a structured event summary for Sage to narrate.
5. **Progression & Party Growth:** Spend gold on thematic gear, titles, and utility/flavor items in the Forge Quartermaster shop. Every 25 Profile Levels (25, 50, 75, 100), unlock a new party slot to recruit another adventurer (up to 5 total), switch active characters freely, and explore deeper local-LLM tracks (voice, plugins, benchmarking, prompt engineering, RAG).

### 2.2 Modest Local Model First
Local Legends is specifically designed so players running modest local models (e.g., 7B–14B 4-bit quantized models on consumer CPUs/GPUs) have a reliable, lag-tolerant experience:
- **Zero-LLM Fast Path:** Every state query and game action is accessible via deterministic text/slash commands without needing LLM tool-calling.
- **Compact Tool & Prompt Surface:** Few, flat, strictly typed tool contracts with short system instructions to fit small context windows (e.g., 4K–8K tokens).
- **Deterministic Fallback Rendering:** If the local model produces malformed output, refuses tool calls, or times out, the engine still executes valid deterministic commands and renders clean, readable MUD-style text output directly.

---

## 3. V1 Features & Explicit Non-Goals

### 3.1 V1 Features (In Scope)
- **Text-first solo RPG/MUD experience** inside Hermes.
- **Sage** Dungeon Master & local-LLM mentor persona.
- **Full Character Creation** with suggestions, skip, and randomize (name, class, gender, 11 ancestries, 7 appearance fields).
- **Party System** supporting up to 5 characters, active-character switching, and automatic slot unlocks at Profile Levels 25, 50, 75, and 100.
- **Deterministic Progression Engine:** XP curve, `3 gold per XP` economy, character leveling, and Profile Level calculation.
- **Real Local-LLM Quest System:** Structured quest tracks (harness install, model selection/download, inference, voice, plugins, benchmarking, optimization) plus repeatable lab bounties with deterministic verification.
- **Inventory & Gear System:** Gold sink with deterministic shop items, equipment slots, and thematic flavor bonuses/titles.
- **External Versioned Save System:** Stored outside the plugin directory with atomic writes, rolling backups, and forward schema migration support.
- **Modular Core Engine:** Completely independent of Hermes (`engine/` has zero Hermes imports), with all tuning constants centralized in one config/constants module (`balance`).

### 3.2 V1 Explicit Non-Goals (Out of Scope)
- No public leaderboards.
- No guilds, clans, or social hubs.
- No hosted profiles, cloud saves, user accounts, or external telemetry servers.
- No generated art, sprites, portraits, or image generation pipelines.
- No multiplayer, co-op, trading, or PvP.
- No 2D or 3D graphical game client or map renderer.
- No LLM-controlled state mutations or dynamic LLM-invented XP/gold/item grants.

---

## 4. Character & Party Model

### 4.1 Character Attributes

| Field | Required? | Constraints / Allowed Values | Skip / Randomize |
|---|---|---|---|
| `id` | Auto | Immutable UUID / slug generated by engine | N/A |
| `name` | Yes (defaultable) | 1–40 printable chars, trimmed; unique within party (case-insensitive) | Randomize generates curated fantasy/tech-lore name; skip uses a generated default |
| `class` | Yes (defaultable) | Enum of V1 classes (see §4.2) | Suggestions offered; skip/randomize picks from V1 classes |
| `gender` | Optional | Free-form string (0–32 chars) or curated suggestions (e.g., `female`, `male`, `non-binary`, `agender`, `unspecified`) | Skip sets `null` (displayed as `Unspecified`); randomize selects from suggestions |
| `ancestry` | Yes (defaultable) | **Strict closed enum (11 values):** `human`, `elf`, `dwarf`, `halfling`, `gnome`, `half-elf`, `half-orc`, `orc`, `tiefling`, `dragonborn`, `goblin` | Suggestions offered; skip defaults to `human` or prompts randomize; randomize picks uniformly from the 11 |
| `appearance.height` | Optional | Free-form (0–40 chars) or curated suggestions (e.g., `short`, `average`, `tall`, `towering`, `compact`) | Skip → `null`; randomize picks suggestion |
| `appearance.build` | Optional | Free-form (0–40 chars) or curated suggestions (e.g., `slender`, `athletic`, `stocky`, `broad-shouldered`, `wiry`) | Skip → `null`; randomize picks suggestion |
| `appearance.skin` | Optional | Free-form (0–40 chars) or ancestry-appropriate curated suggestions | Skip → `null`; randomize picks suggestion |
| `appearance.hair` | Optional | Free-form (0–60 chars) or curated suggestions (color + style, e.g., `silver braided`, `cropped obsidian`, `bald`) | Skip → `null`; randomize picks suggestion |
| `appearance.eyes` | Optional | Free-form (0–40 chars) or curated suggestions (e.g., `amber`, `emerald`, `steel gray`, `glowing violet`) | Skip → `null`; randomize picks suggestion |
| `appearance.makeup` | Optional | Free-form (0–60 chars) or curated suggestions (e.g., `none`, `kohl eyeliner`, `subtle shimmer`, `arcane cheek runes`) | Skip → `null`; randomize picks suggestion |
| `appearance.facial_hair` | Optional | Free-form (0–60 chars) or curated suggestions (e.g., `none`, `trimmed beard`, `braided beard`, `stubble`, `handlebar mustache`) | Skip → `null`; randomize picks suggestion |

All character creation fields are validated deterministically. Control characters and excessively long inputs are rejected cleanly.

### 4.2 V1 Character Classes (Provisional — Not Settled)
The six classes below are **provisional** and defined in `engine/balance.py` so they can be retuned or replaced after playtesting without touching game logic. Classes flavor Sage's narration, starting equipment, and suggested quest tracks while keeping core XP/gold math identical and fair across all classes in V1:
- **Artificer** — Tooling, harnesses, plugins, and hardware wrangling.
- **Scholar** — Prompt craft, evaluation, quantization study, and local RAG.
- **Bard** — Voice pipelines (STT/TTS), personas, and interactive dialogue.
- **Ranger** — Model scouting, benchmarking, and hardware optimization.
- **Sentinel** — Privacy, offline security, sandboxing, and resilient local setups.
- **Alchemist** — Experimentation, parameter tuning (temperature, context, samplers), and model blending.

*(Note: Classes carry no hidden XP multipliers in V1 so balancing remains transparent and easy to audit; future versions can expand class perks without breaking V1 saves.)*

### 4.3 Party, Active Character & Unlock Rules
- **Starting Roster:** Player begins with 1 unlocked slot (Slot 1) and creates Character #1 at **Level 1** (`xp = 0`).
- **Active Character Rule:** Exactly one character is marked `active_character_id` at any time. **Only the active character earns XP and gains character levels** when quests are completed.
- **Switching Active Character:** Supported at any time outside an active character-creation wizard via deterministic command/tool (`switch_active_character(character_id)`). Switching does not penalize XP, gold, or active quests.
- **Shared vs. Character-Owned Resources:**
  - **Character-owned:** `xp`, `level`, `equipped_items`, character identity/appearance, creation timestamp.
  - **Profile-owned (shared across party):** `gold` (wallet), `inventory` (unequipped stash), `completed_quests` (story quest registry), `bounty_history`, `unlocked_slots`. *(Rationale in `DECISIONS.md` ADR-004/008: prevents frustrating item-muling between alts in a solo learning RPG while keeping character progression distinct.)*
- **Profile Level Formula:**
  $$\text{Profile Level} = \sum_{c \in \text{party}} c.\text{level}$$
- **Party Slot Unlocks:**
  - Maximum party size: **5** (`MAX_PARTY_SIZE = 5`).
  - Unlock interval: **Every 25 Profile Levels** (`PARTY_UNLOCK_INTERVAL = 25`), i.e. thresholds **25, 50, 75, 100**.
  - Formula:
    $$\text{unlocked\_slots} = \min\!\left(5,\; 1 + \left\lfloor \frac{\text{Profile Level}}{25} \right\rfloor\right)$$
  - Newly recruited party members always start at **Level 1** (`xp = 0`).
  - **Important Level-Sum Behavior (Explicitly Defined):** Because a new recruit starts at Level 1 and Profile Level is the sum of all party members' levels, creating Character #2 right after reaching Profile Level 25 immediately raises Profile Level from `25` to `26` (`25 + 1`). Similarly, creating Character #3 at Profile Level 50 raises Profile Level to `51`, Character #4 at 75 raises it to `76`, and Character #5 at 100 raises it to `101`.
  - **Edge Case — Deferred Recruitment:** If a player reaches Profile Level 50 on Character #1 without creating Character #2 yet, `unlocked_slots` is `3` (2 empty slots available). Creating Character #2 and Character #3 brings Profile Level to `52`. Unlocked slots never shrink because levels never decrease.

---

## 5. XP, Gold & Leveling

All balancing numbers live in a single constants/config module (`engine/balance.py` — see `DECISIONS.md` ADR-002). **The XP curve (`XP_BASE`, `XP_STEP`), quest tier rewards, daily bounty cap, and the six proposed classes are provisional (not settled)** and are kept strictly in `engine/balance.py` so they can be retuned after playtesting without touching game logic.

**Internal XP Helper Boundary Rule:** Any internal reward-awarding helper that takes an XP amount (e.g., `_award_quest_reward(profile, xp_amount)`) is strictly engine-private and must **never** be exported to `hermes_adapter/` or exposed as an LLM tool.

### 5.1 Gold Conversion Rule
- Every quest/bounty completion grants gold deterministically at **3 gold per base XP**:
  $$\text{gold\_awarded} = \text{base\_xp} \times 3$$
- **No Gold Compounding:** Provisional XP bonus gear (capped at `+25%`, integer floor division `bonus_xp = (base_xp * bonus_pct) // 100`) boosts character XP only (`effective_xp = base_xp + bonus_xp`) and grants **no extra gold**. Completion records and events always report `base_xp`, `bonus_xp`, `effective_xp`, and `gold_awarded`.
- Gold is spendable in the Quartermaster Shop (**V1 is buy-only — no selling or refunds**; items are unique: one copy in shared profile inventory, one equipped holder at a time). Spending gold **never** reduces XP or character level.
- Total lifetime XP and current gold balance are tracked separately.

### 5.2 Proposed XP Curve (Single Character)
Each character starts at **Level 1** with `0 XP`. The XP required to advance from Level $L$ to Level $L + 1$ ($L \ge 1$) follows a clean linear-step (quadratic cumulative) curve:

$$\Delta\text{XP}(L) = \text{XP\_BASE} + \text{XP\_STEP} \cdot (L - 1)$$

With proposed V1 constants:
- `XP_BASE = 100` (Level 1 → Level 2 costs exactly `100 XP`, so the first onboarding quest gives an immediate, clean Level 2!)
- `XP_STEP = 10` (each subsequent level costs `+10 XP` more than the prior level)

The exact cumulative XP required for a single character to reach Level $N$ (starting at Level 1) is:

$$\text{XP}_{\text{cum}}(N) = \sum_{L=1}^{N-1} \bigl(100 + 10(L - 1)\bigr) = 5(N - 1)(N + 18)$$

#### Single-Character Level Checkpoints

| Character Level ($N$) | XP Needed for Next Level ($\Delta\text{XP}(N)$) | Cumulative XP to Reach Level $N$ | Cumulative Gold Earned ($3\times\text{XP}$) |
|---:|---:|---:|---:|
| 1 | 100 | 0 | 0 |
| 2 | 110 | 100 | 300 |
| 5 | 140 | 460 | 1,380 |
| 10 | 190 | 1,260 | 3,780 |
| 15 | 240 | 2,310 | 6,930 |
| 20 | 290 | 3,610 | 10,830 |
| **25** | **340** | **5,160** | **15,480** |
| **50** | **590** | **16,660** | **49,980** |
| **75** | **840** | **34,410** | **103,230** |
| **100** | **1,090** | **58,410** | **175,230** |

### 5.3 Cumulative XP to Reach Profile Levels 25, 50, 75, and 100

Because individual character leveling gets progressively steeper while newly unlocked recruits start at Level 1, the total XP needed to hit Profile Levels 50, 75, and 100 depends on whether the player rotates in newly unlocked party members or stays on a single character.

#### Path A — Optimal Party-Rotation Path (Recommended Playstyle)
Player recruits each newly unlocked adventurer immediately and levels the new recruit from Level 1 → Level 25 (`24` level-ups = `5,160 XP`). Because recruiting immediately adds `+1` to Profile Level (e.g., `25 → 26`), bringing each recruit from Level 1 → Level 25 adds `25` net Profile Levels (`+1` on recruit + `24` level-ups) and is strictly the lowest-XP path to every unlock milestone!

| Profile Level Milestone | Party Unlocked | Party Levels at Milestone | Incremental XP from Previous Milestone | Cumulative XP | Cumulative Gold ($3\times\text{XP}$) |
|---:|---|---|---:|---:|---:|
| **25** | Slot 2 (2/5) | `[25]` | 5,160 | **5,160** | 15,480 |
| **50** | Slot 3 (3/5) | `[25, 25]` | 5,160 | **10,320** | 30,960 |
| **75** | Slot 4 (4/5) | `[25, 25, 25]` | 5,160 | **15,480** | 46,440 |
| **100** | Slot 5 (5/5) | `[25, 25, 25, 25]` | 5,160 | **20,640** | 61,920 |

*(Recruiting Character #5 at Level 1 immediately brings Profile Level to 101: `[25, 25, 25, 25, 1]`.)*

#### Path B — Single-Character (Main-Only) Path
If a player never switches away from Character #1:

| Profile Level Milestone | Party Levels | Cumulative XP | Cumulative Gold ($3\times\text{XP}$) |
|---:|---|---:|---:|
| **25** | `[25]` | **5,160** | 15,480 |
| **50** | `[50]` | **16,660** | 49,980 |
| **75** | `[75]` | **34,410** | 103,230 |
| **100** | `[100]` | **58,410** | 175,230 |

**Design Payoff:** Recruiting and leveling new party members reaches Profile Level 100 in **~2.83× less XP** than solo-grinding one character (`20,640` vs. `58,410`), naturally rewarding players for engaging with the party system without blocking solo-main players.

### 5.4 Leveling Invariants
- A single quest award may trigger multiple level-ups (e.g., a `450 XP` milestone quest on a Level 1 character advances them directly to Level 4 with `120 XP` remaining toward Level 5).
- Level is always deterministically derived from `character.xp` via `level_for_xp(xp)` (and verified against stored `level` on load).
- There is no hard cap on individual character level in V1 (levels above 100 continue using `100 + 10 * (L - 1)`), while `unlocked_slots` caps cleanly at `5`.

### 5.5 Party HP Decay, Activity Reset & Recovery Potions (Schema v2)
- **Per-Character HP:** Every party member has an individual HP bar (`0 .. MAX_CHARACTER_HP`, provisional `100` in `engine/balance.py`), starting at 100% HP.
- **Whole-Party Inactivity Decay:** Every full `HP_DECAY_INTERVAL_HOURS` (`24h`, provisional) with zero interaction with the local LLM stack reduces **every** party member (both active and benched) by `HP_DECAY_PCT_PER_INTERVAL` (`10%`, provisional) of max HP. After 10 full days (`240h`) with zero interaction, the party reaches `0 HP` (Fainted).
- **Activity Reset:** **Any** verified interaction with the local LLM stack (chatting via `pre_llm_call`, model/setup progression, quest activity) resets the **entire party** to `100%` HP — no gradual heal rate. Activity timestamps are emitted exclusively by the adapter (`caller_source == "system"`) and computed deterministically from injected clocks (zero wall-clock reads inside `engine/health.py`).
- **Tired & Fainted States:**
  - **Tired:** `0 < hp <= 40%` max HP (`HP_TIRED_THRESHOLD_PCT`, provisional) — marked `[TIRED]` in `status`, `sheet`, `party`, and the Sage state snapshot.
  - **Fainted:** `hp == 0` — marked `[FAINTED]`. Fainted characters **cannot be the active character** and **cannot earn XP**. If the active character faints, `active_character_id` clears to `None` and the engine prompts the player to switch to a conscious party member (`/legends switch <id>`) or revive (`/legends heal <id>` or any local LLM interaction).
- **Recovery Potion (Only Partial Heal):** `item_recovery_potion` (`150g` provisional, stackable consumable in the Quartermaster shop) restores `+40%` max HP (`POTION_HEAL_PCT`, provisional, capped at `MAX_CHARACTER_HP`) to one party member and can revive a fainted character. Buying and using potions (`/legends heal [character_id]`) are strictly **player-caller only** — never exposed as LLM tools.
- **Save Migration (`v1 -> v2`):** `CURRENT_SCHEMA_VERSION = 2`. Existing v1 saves migrate automatically on load with a timestamped pre-migration backup: every character defaults to full `MAX_CHARACTER_HP` (`100`) and `profile.last_activity` is initialized to the migration timestamp so existing saves experience **zero retroactive decay**.

---

## 6. Quest Structure, Verification & Pacing

### 6.1 Quest Tiers & Reward Schedule
All XP rewards are fixed constants mapped to quest tiers in `balance`:

| Tier | Name | Typical Real-World Scope | XP Reward | Gold Reward ($3\times$) | Repeatability |
|---|---|---|---:|---:|---|
| **Tier 1** | Spark (Onboarding) | 5–15 min foundational setup (hardware check, install harness, first prompt) | `100 XP` | `300 g` | One-time (profile-scoped) |
| **Tier 2** | Delve (Core Skill) | 15–45 min setup or configuration (download & verify model, quantization test, system prompt, install/try a plugin) | `250 XP` | `750 g` | One-time (profile-scoped) |
| **Tier 3** | Citadel (Major Milestone) | 45–90+ min integration (local voice STT/TTS pipeline, full benchmark suite, local RAG/tool-calling workflow) | `450 XP` | `1,350 g` | One-time (profile-scoped) |
| **Bounty** | Lab Contract (Repeatable) | Ongoing experimentation (benchmark a *new* model, test a *new* plugin, compare a *new* quant, run a prompt trial) | `150 XP` | `450 g` | Repeatable with normalized unique `target_key` + daily cap (`MAX_DAILY_BOUNTIES = 5`, counted per provisional UTC calendar date) |

**Typical Quest Benchmark:** Standard Delve quests award **`250 XP`** (`750 gold`), which is also the approximate mean across a mixed campaign of Tier 1, Tier 2, Tier 3, and Lab Bounties.

### 6.2 Pacing: Quests Required to Reach Profile Level Milestones

#### Under Optimal Party Rotation (`5,160 XP` per unlock tier)

| Milestone | Cumulative XP | At Typical Quest (`250 XP`) | At Mix of Tier 1–3 Quests (`~265 XP` avg) | At Repeatable Bounties Only (`150 XP`) | At Major Quests Only (`450 XP`) |
|---|---:|---:|---:|---:|---:|
| **Profile Level 25** (Slot 2) | 5,160 | **~21 quests** (20.6) | **~20 quests** | ~35 bounties (34.4) | ~12 quests (11.5) |
| **Profile Level 50** (Slot 3) | 10,320 | **~42 quests** (41.3) | **~39 quests** | ~69 bounties (68.8) | ~23 quests (22.9) |
| **Profile Level 75** (Slot 4) | 15,480 | **~62 quests** (61.9) | **~59 quests** | ~104 bounties (103.2) | ~35 quests (34.4) |
| **Profile Level 100** (Slot 5) | 20,640 | **~83 quests** (82.6) | **~78 quests** | ~138 bounties (137.6) | ~46 quests (45.9) |

#### Under Single-Character Only (`Main-Only` Path)

| Milestone | Cumulative XP | At Typical Quest (`250 XP`) |
|---|---:|---:|
| **Profile Level 25** | 5,160 | **~21 quests** (20.6) |
| **Profile Level 50** | 16,660 | **~67 quests** (66.6) |
| **Profile Level 75** | 34,410 | **~138 quests** (137.6) |
| **Profile Level 100** | 58,410 | **~234 quests** (233.6) |

#### V1 Core Quest Catalog Summary (45 One-Time Quests + 4 Repeatable Bounties)
The V1 static catalog (`engine/quests_data.py`) ships **45 one-time profile-scoped core quests** (9 per track across all 5 tracks: 8 Tier 1 = `800 XP`, 22 Tier 2 = `5,500 XP`, 15 Tier 3 = `6,750 XP`) totaling **`13,050 XP`** (`39,150 gold` base), plus **4 repeatable Lab Bounty templates** (`150 XP` each, daily cap counted per provisional **UTC calendar date**).

- **Profile Level 25 (`5,160 XP`):** Reached cleanly through early core quests (~19–26 quests depending on track order).
- **Profile Level 50 (`10,320 XP` on party rotation):** Surpassed by one-time core quests alone (39 quests in tier-first order = `10,350 XP`, with 6 Tier 3 quests / `2,700 XP` still remaining toward Profile Level 75), so leveling later party members never depends solely on capped repeatable bounties.
- **Retroactive Credit & Modest Hardware:** Every quest is harness-agnostic (Ollama / LM Studio / llama.cpp / Jan / KoboldCpp / vLLM), accessible on CPU-only machines and offline audio-file workflows, and completable retroactively without reinstalling.

### 6.3 V1 Quest Tracks (Real Local-LLM Tasks)
1. **Track I — The Forge (Foundations):** Inspect CPU/RAM/GPU/VRAM; install a local LLM harness (e.g., Ollama, llama.cpp, LM Studio, vLLM, or Hermes-backed runtime); verify runtime version; run first local completion.
2. **Track II — Choosing the Blade (Models & Quantization):** Understand parameter sizes & quantization (Q4_K_M, Q5, Q8); choose and download a model suited to local hardware; compare two models or quantizations on the same prompt.
3. **Track III — The Voice of the Dungeon (Audio & Speech):** Configure local Speech-to-Text (e.g., Whisper/faster-whisper) and/or Text-to-Speech (e.g., Piper/Kokoro); complete an end-to-end voice interaction loop.
4. **Track IV — Relics & Extensions (Plugins & Tools):** Discover, install, and run a local plugin/extension or tool call; configure a safe system prompt or persona preset.
5. **Track V — Trials of Speed (Benchmarking & Tuning):** Measure tokens/sec (generation & prompt eval), TTFT, and memory usage; tune context length, GPU offload layers, or sampling parameters and log a measurable improvement.
6. **Lab Contracts (Repeatable Bounties):** *Scout a New Model* (unique `model_id`), *Benchmark a New Setup* (unique `model_id+quant`), *Test a New Plugin* (unique `plugin_id`), *Prompt-Craft Challenge* (structured constraint test).

### 6.4 Quest Data Schema
Every quest is defined statically in a deterministic quest registry (JSON/Python data module):
- `id`: unique immutable slug (e.g., `forge_install_harness`)
- `title`: display title
- `track`: track identifier (`forge`, `models`, `voice`, `plugins`, `benchmark`, `bounty`)
- `tier`: `tier_1` | `tier_2` | `tier_3` | `bounty` (XP is looked up from `balance.QUEST_TIER_XP[tier]`, never hardcoded arbitrarily per call)
- `prerequisites`: list of required `quest_id`s
- `repeatable`: boolean
- `target_key_required`: boolean (for bounties, e.g., normalized `model_id` so the same model cannot be farmed twice)
- `verification_modes`: ordered list of supported deterministic verification methods
- `evidence_schema`: deterministic validator rules (regex/fields/ranges)
- `sage_brief`: concise hint & learning objectives for Sage to weave into narration

### 6.5 Deterministic Verification Model (Three Tiers)
The LLM **never** decides whether a quest passed, and **the LLM must never submit quest evidence on the player's behalf**. Quest completion requires **player-originated** evidence or confirmation, or a deterministic automated probe, evaluated by the engine's deterministic `QuestVerifier`:

1. **`automated_probe` (Preferred when supported by Hermes/Host):**
   - Engine calls a safe, read-only adapter hook (if Hermes exposes one; see §9 Open Questions) — e.g., checking installed harness binary/version or querying a local model list endpoint.
   - Pure deterministic pass/fail rule evaluated in code.
2. **`structured_evidence` (Universal, works even in strict sandboxes):**
   - **Player** directly submits concrete output or metrics via a player-originated command (e.g., `/legends verify <quest_id> ...` with pasted `--version` output, `ollama list` snippet, or benchmark numbers `{model_name, tokens_per_sec, prompt_eval_tps, context_length}`). **Never submitted via an LLM tool call.**
   - Deterministic parsers validate format, sanity bounds (e.g., `0.1 <= tokens_per_sec <= 10000`), non-empty identifiers, and quest-specific markers.
3. **`player_attestation` (Explicit Fallback for Platform Variance):**
   - For OS/hardware-specific tasks where automated inspection isn't available (e.g., confirming local TTS audio actually played through speakers), the player runs an explicit deterministic confirmation command (`/legends confirm-quest <quest_id> --note "..."`).
   - **Critical Safeguard & Open Requirement (H-08):** Only player-originated evidence/confirmation or a deterministic automated probe may complete a quest. **If Hermes cannot reliably distinguish player-originated input from LLM tool calls (`H-08`), the Hermes adapter must gate quest completion some other way.** This is tracked as an **open requirement, not a solved problem**, and must be designed explicitly once `H-08` is verified.

---

## 7. Sage's Responsibilities & Guardrails

**Sage** is the in-world Dungeon Master, archivist, and local-LLM mentor.

### 7.1 What Sage MUST Do
- **Narrate** deterministic engine events (character creation, quest acceptance, verification results, level-ups, gold earned, gear purchases, party unlocks) with warm, vivid, concise fantasy-meets-computing flavor.
- **Teach** local LLM concepts accurately (VRAM vs. RAM, GGUF quantization, tokens/sec, context windows, voice pipelines, tool calling) tailored to the player's actual hardware and skill level.
- **Guide & Troubleshoot** when a player gets stuck installing a harness, downloading a model, or running a benchmark.
- **Suggest Quests** strictly from the engine's list of currently **eligible** quests (`get_available_quests()`).
- **Respect Context Budgets** so modest local models stay fast and coherent (concise replies, structured state snapshots injected by the engine rather than relying on long chat history).

### 7.2 What Sage MUST NEVER Do
- Never invent, calculate, override, or pass `xp`, `gold`, `level`, `inventory`, or `unlocked_slots` values to the engine.
- Never claim a quest was completed, XP was awarded, or an item was granted unless the deterministic engine returned a confirmed `ActionResult(ok=True, ...)` for that turn.
- Never invent non-existent quest IDs, item IDs, or ancestries.
- Never silently mutate character state or auto-confirm player attestations.

### 7.3 Prompt & State Injection Contract
Before each Sage turn, the engine builds a **compact deterministic state summary** (~150–250 tokens max) containing:
- Active character summary (name, class, ancestry, level, XP progress to next level)
- Party summary (count / unlocked slots, Profile Level, next unlock threshold)
- Gold balance & active quests (IDs + titles)
- Up to 3 recommended available quests (IDs + titles)
- Last deterministic engine event (if any, e.g., `QUEST_COMPLETED: +250 XP, +750 gold, Level 3 -> 4`)

This keeps modest 7B/8B local models grounded in ground-truth state without bloating context.

---

## 8. Save-Data Structure, Storage & Migration

### 8.1 Save Location (Outside Plugin Code)
Player progress **must never** be stored inside the plugin installation directory so plugin updates, reinstalls, or rollbacks never erase saves.

Resolution order:
1. **Explicit override** via environment variable `LOCAL_LEGENDS_SAVE_DIR` (ideal for tests and power users).
2. **Hermes-provided plugin persistent data directory**, if Hermes offers a stable external data path (see §9 Open Question H-05).
3. **OS-standard user data directory fallback:**
   - Linux: `${XDG_DATA_HOME:-~/.local/share}/local-legends/`
   - macOS: `~/Library/Application Support/local-legends/`
   - Windows: `%LOCALAPPDATA%\local-legends\`

Files inside the save directory:
- `profile.json` — Active save file (UTF-8 JSON, pretty-printed with 2-space indent for inspectability)
- `profile.json.bak` — Rolling backup of the previous known-good save
- `backups/profile.v{N}.{timestamp}.bak` — Automatic snapshot created immediately before any schema migration

### 8.2 Save Schema (`schema_version = 1`)

```json
{
  "schema_version": 1,
  "profile_id": "prof_01J...",
  "created_at": "2026-12-10T23:00:00Z",
  "updated_at": "2026-12-10T23:45:00Z",
  "active_character_id": "char_01J...",
  "gold": 1500,
  "lifetime_xp": 500,
  "unlocked_slots": 1,
  "characters": [
    {
      "id": "char_01J...",
      "name": "Lyra",
      "class": "artificer",
      "gender": "female",
      "ancestry": "elf",
      "appearance": {
        "height": "tall",
        "build": "slender",
        "skin": "warm bronze",
        "hair": "silver braided",
        "eyes": "amber",
        "makeup": "subtle shimmer",
        "facial_hair": null
      },
      "xp": 500,
      "level": 5,
      "equipped": {
        "weapon": "item_rusty_compiler_staff",
        "trinket": null,
        "cloak": null,
        "title": "title_first_spark"
      },
      "created_at": "2026-12-10T23:00:00Z"
    }
  ],
  "inventory": [
    {
      "item_id": "item_rusty_compiler_staff",
      "quantity": 1,
      "acquired_at": "2026-12-10T23:30:00Z"
    }
  ],
  "active_quests": [
    {
      "quest_id": "models_choose_first_model",
      "started_at": "2026-12-10T23:40:00Z"
    }
  ],
  "completed_quests": {
    "forge_install_harness": {
      "completed_at": "2026-12-10T23:20:00Z",
      "character_id": "char_01J...",
      "verification_mode": "structured_evidence",
      "base_xp": 100,
      "bonus_xp": 0,
      "effective_xp": 100,
      "gold_awarded": 300
    },
    "models_download_first": {
      "completed_at": "2026-12-10T23:32:00Z",
      "character_id": "char_01J...",
      "verification_mode": "structured_evidence",
      "base_xp": 250,
      "bonus_xp": 0,
      "effective_xp": 250,
      "gold_awarded": 750
    }
  },
  "bounty_completions": [
    {
      "quest_id": "bounty_benchmark_model",
      "target_key": "llama3.2:3b-q4_k_m",
      "completed_at": "2026-12-10T23:44:00Z",
      "character_id": "char_01J...",
      "base_xp": 150,
      "bonus_xp": 0,
      "effective_xp": 150,
      "gold_awarded": 450
    }
  ],
  "preferences": {
    "concise_mode": false
  }
}
```

### 8.3 Atomic Writes & Corruption Recovery
1. Serialize new state to JSON and validate schema invariants before writing.
2. Write to temporary sibling file `profile.json.tmp` and flush/fsync.
3. If `profile.json` exists, copy/rotate it to `profile.json.bak`.
4. Atomically replace `profile.json` with `profile.json.tmp` (`os.replace`).
5. On load: if `profile.json` fails JSON parse or schema validation, do **not** silently overwrite it with an empty profile; surface a clear error and offer/attempt read-only inspection or restoration from `profile.json.bak`.

### 8.4 Versioning & Migration Plan
- Every save file contains a required integer `schema_version` (V1 = `1`).
- A deterministic `MigrationRegistry` stores pure step functions: `migrate_v1_to_v2(data) -> data`, `migrate_v2_to_v3(data) -> data`, etc.
- Load pipeline:
  1. Read raw JSON and inspect `schema_version`.
  2. If `schema_version == CURRENT_SCHEMA_VERSION`: validate and load.
  3. If `schema_version > CURRENT_SCHEMA_VERSION`: **reject cleanly** with an explicit message ("Save was created by a newer version of Local Legends; please update the plugin") — never downgrade or overwrite.
  4. If `schema_version < CURRENT_SCHEMA_VERSION`:
     - Copy raw file to `backups/profile.v{old}.{utc_timestamp}.bak`.
     - Run sequential migrations `v -> v+1` up to `CURRENT_SCHEMA_VERSION`.
     - Validate migrated payload against current strict schema + recalculate derived invariants (e.g., `level` from `xp`, `unlocked_slots` from Profile Level).
     - Atomically save migrated file. If any migration step raises an error, abort without modifying the original `profile.json` and report the failure cleanly.

---

## 9. Hermes Integration Points & Open Questions

The core engine (`local_legends/engine/`) has **zero dependency on Hermes**. All Hermes-specific wiring lives in a thin `local_legends/hermes_adapter/` package.

Because we do not have access to the target PC or Hermes documentation, **no Hermes APIs are invented here**. `H-01` has a confirmed working assumption (`Python 3.11+` for the engine); **`H-02` through `H-10` remain unverified** and the Hermes adapter stays last:

| ID | Integration Area | What Local Legends Needs | Status / Open Question (Must Verify Against Hermes Docs/PC) |
|---|---|---|---|
| **H-01** | **Plugin Runtime & Language** | Know which language/runtime the engine targets | **Working assumption:** Python 3.11+ for the pure engine. Still verify exact Hermes plugin loading mechanism and guaranteed Python environment before Milestone 9. |
| **H-02** | **Plugin Manifest & Discovery** | Register plugin metadata, version, and entry point | **Unverified:** What manifest format, filename, directory location, and registration hook does Hermes require to discover and load a plugin? |
| **H-03** | **Slash / Text Command Interception** | Route namespaced MUD commands (`/legends status`, `/legends quests`, `/legends sheet`, `/legends switch`, etc.) deterministically *without* invoking the LLM | **Unverified:** Does Hermes support plugin-registered slash commands or pre-LLM message interceptors? Slash commands stay namespaced under `/legends ...` until `H-03` is verified to avoid colliding with Hermes' own commands. |
| **H-04** | **LLM Tool / Function Calling** | Expose strict, flat, read/suggest-safe tools (e.g., `get_state`, `list_available_quests`) to Sage — never quest-evidence submission or XP/gold/level parameters | **Unverified:** How does a Hermes plugin register tools/functions for the active LLM? Does Hermes enforce JSON Schema `additionalProperties: false` before invoking tools, or must the plugin enforce it? |
| **H-05** | **Persistent Data Directory** | Store player saves outside plugin code | **Unverified:** Does Hermes provide a standard per-plugin persistent user-data path (surviving plugin upgrades), or should the plugin default to OS-standard user data directories (`XDG_DATA_HOME` / `%LOCALAPPDATA%` / `Application Support`)? |
| **H-06** | **System Prompt / Persona Injection** | Inject Sage's persona instructions and compact deterministic state snapshot each turn | **Unverified:** How can a plugin set/append system prompt context or switch into a "Local Legends / Sage" session mode inside Hermes? |
| **H-07** | **Host / Local Environment Probes** | Optional Tier-1 `automated_probe` verification (e.g., checking installed harness or model list) | **Unverified:** Does Hermes expose safe read-only host inspection APIs (or sandboxed command execution with user consent), or are plugins restricted from touching local binaries/localhost ports? |
| **H-08** | **Player-Originated Input vs. LLM Tool Calls** | Enforce that quest completion accepts only player-originated evidence/confirmation or deterministic probes — never LLM-submitted evidence | **Unverified (Open Requirement, Not Solved):** Can Hermes reliably distinguish direct player-originated commands/confirmations from LLM-triggered tool calls? **Requirement:** If Hermes cannot make this distinction, the adapter must gate quest completion some other way before shipping Milestone 9. |
| **H-09** | **Model Capabilities & Metadata** | Adapt prompt verbosity & tool mode for modest local models | **Unverified:** Can a plugin inspect the currently selected model's name, context window size, or whether tool-calling is supported? |
| **H-10** | **Error & Streaming UX** | Render deterministic fallback text cleanly when a local model stalls or outputs invalid tool calls | **Unverified:** How do plugins emit direct formatted text (Markdown/ANSI/plain text) to the user when bypassing or recovering from an LLM error? |

---

## 10. Handling Invalid LLM Output

Local Legends treats **all LLM output as untrusted input** at the engine boundary.

### 10.1 Hard Security & State-Integrity Rules
1. **Forbidden Parameters & Non-Exported XP Helpers:** No public engine method or Hermes tool schema accepts `xp`, `gold`, `level`, `unlocked_slots`, `completed_quests`, or `bypass_verification`. Any internal reward-awarding helper that takes an XP amount must **never** be exported to `hermes_adapter/` or exposed as an LLM tool. Any tool payload containing unexpected or forbidden keys is **immediately rejected** (`additionalProperties: false` + explicit runtime key check).
2. **No LLM Quest-Evidence Submission:** The LLM must never submit quest evidence or quest-completion confirmations on the player's behalf. Quest completion requires player-originated evidence/confirmation or a deterministic automated probe (see §6.5 and `H-08`).
3. **Typed Lookup Only:** Actions reference immutable IDs (`quest_id`, `character_id`, `item_id`). Unknown or hallucinated IDs return a structured `INVALID_ID` error with a short list of valid IDs (to help modest models self-correct).
4. **Closed Enum Validation:** `ancestry` must match one of the exact 11 settled values; `class` must match a registered V1 class from `engine/balance.py`; strings are length-capped and stripped of control characters.
5. **State-Transition Guards:**
   - Completing a quest whose prerequisites are unmet → rejected (`PREREQUISITE_NOT_MET`).
   - Completing an already-completed one-time quest → rejected (`ALREADY_COMPLETED`).
   - Submitting a repeatable bounty with a previously claimed `target_key` or exceeding daily cap → rejected (`DUPLICATE_BOUNTY_TARGET` / `DAILY_BOUNTY_CAP`).
   - Creating a character when `len(party) >= unlocked_slots` → rejected (`NO_UNLOCKED_SLOT`).
   - Spending more gold than `profile.gold` → rejected (`INSUFFICIENT_GOLD`).
6. **No Partial Mutations:** Every command validates completely before mutating state or touching disk. Failed commands leave both in-memory state and `profile.json` byte-for-byte unchanged.

### 10.2 Graceful Recovery for Modest Local Models
- **Malformed Tool JSON:** Adapter catches parse errors, does not crash, and returns a compact single-sentence hint (e.g., `"Invalid JSON for get_available_quests. Expected keys: track (optional)."`) with a maximum of 1 automatic retry before falling back to a direct user prompt.
- **Hallucinated State Claims in Prose:** After any state-changing action, the plugin can append a crisp deterministic status footer rendered by code (e.g., `[Engine] +250 XP | +750g | Lyra Lv 4 (120/130 XP) | Profile Lv 4`) so even if a small model misquotes a number in its role-play prose, the player always sees the authoritative numbers.
- **Empty, Garbled, or Timed-Out Narration:** If Sage's LLM response fails or exceeds timeout, the engine emits a clean deterministic MUD fallback response (e.g., rendered quest card, character sheet, or action confirmation) so gameplay never stalls.
