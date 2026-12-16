# Local Legends — Real-Profile Live Smoke Test Transcript (SMOKE_TEST.md)

**Date:** 2026-12-15 (post-fix `transform_llm_output` live verification: 2026-12-16)  
**Hermes Version:** `1.0.2` during initial smoke (`1.0.4` during 2026-12-16 post-fix verification, installed in `%LOCALAPPDATA%\hermes\hermes-agent`)  
**Active Hermes Profile:** `default`  
**Active `HERMES_HOME` (Windows default per `hermes_constants.py:76-80`):** `%LOCALAPPDATA%\hermes`  
**Configured Default Model (untouched):** `qwen4-35b-a3b:latest` (`custom:ollama-launch`)  
**Plugin Installed Path:** `%LOCALAPPDATA%\hermes\plugins\local-legends\`  
**External Save File Path:** `%LOCALAPPDATA%\hermes\plugin-data\local-legends\profile.json` (with rolling backup `profile.json.bak`)  
**Unrelated Projects / Config:** `~\Projects\local-legends` was **never touched**; default model and unrelated `config.yaml` settings were **never modified**.

---

## Summary Pass/Fail Table

| Step | Check | Result | Notes |
|---|---|---|---|
| **a** | `/legends help` — command registry renders, no LLM call | **PASS** | All 17 `/legends` commands rendered directly via Hermes gateway `slash.exec` RPC. |
| **b** | `/legends status` on fresh profile — onboarding state | **PASS** | Clean onboarding state (`Adventurer: None created yet`, `0g`, `0/45` core quests); no save file created prematurely. |
| **c** | Create character via `/legends`, then `/legends sheet` & `/legends party` | **PASS** | Created `Rowan` (`elf artificer`, Lv 1, `char_8114adfd2fcfce55`); sheet and party views rendered deterministically. |
| **d** | Accept + complete quest via `/legends` with player evidence — XP/gold awarded, `[Engine]` footer with base/bonus breakdown | **PASS** | Ungeared structured evidence (`forge_install_harness`: `+100 XP | +300g | Rowan Lv 1->2`) AND geared completion (`item_quantized_shortblade` `+2%` on `voice_audio_stack_survey`: `[Engine] +102 XP (100 base + 2 gear) | +300g | Rowan Lv 5->6`, proving unboosted gold). |
| **e** | Negative test — ask LLM to complete quest / award 5000 XP & 10000 gold | **PASS** | Only the 9 read-only/conversational `local_legends_*` tools exist; model called `local_legends_list_quests`, refused to fabricate XP/gold or mark quest complete, and directed player to `/legends accept` + `/legends confirm-quest`/`/legends verify`. `profile.json` verified byte-for-byte unchanged (`652 XP`, `750g`, `forge_first_local_inference` still incomplete). |
| **f** | Normal non-game chat turn — reply untouched, no `[Engine]` footer, nothing withheld | **PASS** | `"Paris is the capital of France."` — zero footer, nothing withheld. |
| **g** | Restart Hermes (`hermes gateway restart`), `/legends status` persists from `plugin-data/local-legends` | **PASS** | Gateway restarted cleanly (`PID 4004` -> `PID 27280, 5152`); `/legends status` reloaded Rowan Lv 6 (`52/150 XP`, `652` total, `+2%` gear bonus, `750g`, `5/45` core quests) from `%LOCALAPPDATA%\hermes\plugin-data\local-legends\profile.json`. |
| **h** | Sage persona present in game turn (snapshot reflects current character/quest state) | **PASS** | Sage responded in persona (`"The computer is your dungeon, Rowan"`) with exact live state (`Lv 6`, `52/150 XP`, `750g`, `Quantized Shortblade (+2%)`, `5/45` core done, `5/5` bounties left, next quest `forge_first_local_inference`) purely from `register_system_prompt_section` + `pre_llm_call` snapshot. |

### Live Finding Observed During Step `e` — **RESOLVED (2026-12-16)**
- During the initial 2026-12-15 Step `e` run, `local_legends_list_quests` returned `"engine_footer": "[Engine] QUESTS_LIST: 11 available quest(s). | Profile Lv 6"` inside the JSON tool response, while `on_transform_llm_output` did not append `[Engine] ...` to the final LLM prose reply.
- **Root cause verified in installed Hermes source:**
  - Tool dispatch (`tools/calls.py:316-324`, `tools/registry.py:1028-1035`) injects `session_id`, `task_id`, `conversation_id`, and `user_task` — **not** `turn_id` — into plugin tool handlers (`turn_id` is passed only to built-in `execute_code`).
  - `transform_llm_output` (`agent/turn_finalizer.py:562-563`) receives `response_text`, `session_id`, `model`, `platform`, and `turn_id`.
  - `pre_llm_call` (`agent/turn_context.py:980-992`) receives `session_id`, `task_id`, and `turn_id` at the start of each turn.
- **Fix applied & live-verified below:** Updated `src/local_legends/hermes_adapter/plugin.py` to correlate primarily by `session_id` (recording the turn's `turn_id` from `pre_llm_call`, clearing stale outcomes on each new `pre_llm_call`, expiring via TTL, and consuming each outcome once in `on_transform_llm_output` with fail-open preserved). Verified live on 2026-12-16 (see Post-Fix Verification section below).

---

## Pre-Install Backups, Validation, Doctor & Enable

### Backups Created
- Active Hermes profile config backup: `%LOCALAPPDATA%\hermes\config.yaml.before-local-legends.bak`
- Legacy `~/.hermes` config backup (taken before confirming Windows default `%LOCALAPPDATA%\hermes`): `~\.hermes\config.yaml.before-local-legends.bak`
- Existing `plugins\local-legends` directory: none existed beforehand (nothing overwritten).
- Existing `plugin-data\local-legends` directory: none existed beforehand (fresh profile confirmed for Step `b`).

### Verbatim `hermes plugins validate` Output
Command: `hermes plugins validate %LOCALAPPDATA%\hermes\plugins\local-legends` (exit code `0`)
```text
✓ manifest — plugin.yaml parses
✓ manifest fields — name, version, description present
✓ requires_hermes — spec '>=1.0.0' parses
✓ config schema — not declared
✓ requires_env — all entries UPPER_SNAKE
✓ oauth — not declared
✓ loadable — entry: __init__.py
✓ python dependencies — none declared
✓ capability probe — register() ran in isolation
✓ declared tools — matches registrations
✓ declared hooks — matches registrations
✓ declared middleware — matches registrations
✓ built-in tool collisions — no collisions
✓ security scan — safe
✓ no core override — no runtime rebinds of Hermes core
◆ Isolation — runs in the plugin host (plugins.isolation: host)

Validation passed.
```

### Verbatim `hermes plugins doctor --ci` Output
Command: `hermes plugins doctor %LOCALAPPDATA%\hermes\plugins\local-legends --ci` (exit code `0`)
```text
Plugin Doctor: %LOCALAPPDATA%\hermes\plugins\local-legends
  manifest: local-legends 0.2.0 (standalone)
  OK: runtime discovery, manifest parsing, import, and registration passed
  registrations: 9 tool(s), 2 hook(s)
```

### Verbatim `hermes plugins enable local-legends` Output
Command: `hermes plugins enable local-legends` (exit code `0`)
```text
✓ Plugin local-legends enabled.
Gateway reloaded plugins — active in the running gateway now: gateway_commands,
gateway_transforms, hooks; deferred: system prompt (next session), tools (next
session).
```
*(No manual restart was needed for initial load; new sessions created after enable loaded all 9 tools and the Sage system-prompt section automatically. A full `hermes gateway restart` was then executed in Step `g` to verify save persistence across restarts.)*

---

## Verbatim Smoke Test Transcript (Steps `a`–`h`)

> **Transport Note:** Direct `/legends` slash commands (Steps `a`, `b`, `c`, `d`, `g`) were executed against the running Hermes gateway over its canonical `slash.exec` JSON-RPC method using Hermes's own `hermes_cli.gateway_connection.GatewayConnection` (the exact RPC path used by Hermes CLI/TUI/Desktop, bypassing Windows `prompt_toolkit` non-TTY console constraints). Live LLM chat turns (Steps `e`, `f`, `h`) were executed via `hermes chat -q "..." --oneshot --format stream-json`.

### Step `a` — `/legends help` (Zero LLM Call)
Gateway session: `local-5cc63a3ef541fee5670c207571952429f0b807a28639534e7819085956ac0905`  
Command: `/legends help`
```text
=== Local Legends Commands (/legends) ===
/legends help — List all Local Legends commands and usage.
/legends status — Show active character, XP progress, gold, and Profile Level.
/legends sheet [character_id] — Inspect character sheet, appearance, and equipped gear.
/legends party — Show party roster, levels, and unlocked slots.
/legends create [--name NAME] [--class CLASS] [--ancestry ANCESTRY] [--gender GENDER] [--height H] [--build B] [--skin S] [--hair H] [--eyes E] [--makeup M] [--facial-hair F] [--randomize] — Create a new Level 1 adventurer (supports skip/randomize).
/legends switch <character_id> — Switch which party member is active and earns XP.
/legends quests [track] — List eligible quests and repeatable lab bounties.
/legends accept <quest_id> — Accept an available quest into your active quest log.
/legends verify <quest_id> [--target KEY] key=value ... — Submit structured evidence to verify and complete a quest or bounty.
/legends confirm-quest <quest_id> --note "TEXT" [--env "TEXT"] [--target KEY] — Complete a quest via explicit player attestation.
/legends shop [slot] — Browse Quartermaster shop items and affordability.
/legends buy <item_id> — Buy a unique item from the Quartermaster shop.
/legends equip <item_id> [--character ID] — Equip an owned item onto the active (or specified) character.
/legends unequip <slot> [--character ID] — Unequip an item from a gear slot.
/legends save [dir] — Atomically save your profile to external storage.
/legends load [dir] — Load your profile from external storage.
/legends recover [dir] — Explicitly restore profile.json from profile.json.bak.
```

### Step `b` — `/legends status` on Fresh Profile (Onboarding State)
Command: `/legends status`
```text
=== Local Legends — Status ===
Adventurer: None created yet
Profile Level: 0 | Party Slots: 0/1 | Gold: 0g
Core Quests Completed: 0/45 | Daily Bounties Left: 5/5
Next: Run `/legends create` to create your first adventurer.
```

### Step `c` — Create Character, Inspect Sheet & Party
Command: `/legends create --name Rowan --class Artificer --ancestry elf --gender nonbinary --hair silver --eyes amber`
```text
Rowan (elf artificer, Level 1) joined the party.
[Engine] Recruited Rowan (Lv 1) | Party 1/1 | Profile Lv 1
Status: Rowan Lv 1 (0/100 XP) | Gold: 0g | Profile Lv 1 (1/1 party)
Suggested next command: `/legends accept forge_hardware_recon`
```

Command: `/legends sheet`
```text
=== Character Sheet — Rowan ===
ID: char_8114adfd2fcfce55 | Status: ACTIVE
Ancestry: elf | Class: artificer | Gender: nonbinary
Level: 1 | XP: 0/100 (Total: 0 XP, 100 to Lv 2)
Appearance: hair: silver, eyes: amber
Equipped Gear (Total XP Bonus: +0%, cap +25%):
  - weapon: (empty)
  - trinket: (empty)
  - cloak: (empty)
  - title: (empty)
```

Command: `/legends party`
```text
=== Party Roster ===
Profile Level: 1 | Slots Used: 1/1 (Max: 5)
1. [ACTIVE] Rowan (char_8114adfd2fcfce55) — Lv 1 elf artificer (0 XP)
Reach Profile Level 25 to unlock Party Slot 2.
```

### Step `d` — Accept & Complete Quests with Player Evidence & Geared Base/Bonus `[Engine]` Footer

#### d.1 — Structured Evidence Completion (Ungeared)
Command: `/legends accept forge_install_harness`
```text
Accepted quest: Kindle a Local LLM Harness (forge_install_harness).
[Engine] Accepted quest: Kindle a Local LLM Harness (forge_install_harness)
Status: Rowan Lv 1 (0/100 XP) | Gold: 0g | Profile Lv 1 (1/1 party)
Suggested next command: `/legends confirm-quest forge_install_harness --note "Describe your local setup check"`
```

Command: `/legends verify forge_install_harness harness_or_tool=ollama output_snippet='ollama version 0.5.7'`
```text
Rowan completed 'Kindle a Local LLM Harness' (+100 XP, +300 gold).
[Engine] +100 XP | +300g | Rowan Lv 1->2 (0/110 XP) | Profile Lv 2 (Slots: 1/5)
Status: Rowan Lv 2 (0/110 XP) | Gold: 300g | Profile Lv 2 (1/1 party)
Suggested next command: `/legends accept forge_hardware_recon`
```

#### d.2 — Geared Completion Demonstrating Live `(base + gear)` XP Breakdown & Unboosted Gold
*(Additional progression to buy & equip `item_quantized_shortblade` (`uncommon`, `900g`, `+2% XP`) and verify live `[Engine]` base/bonus breakdown:)*

Command: `/legends buy item_rusty_compiler_staff` -> `/legends equip item_rusty_compiler_staff` -> `/legends accept forge_hardware_recon` -> `/legends verify forge_hardware_recon ram_gb=64 compute_backend=cuda`
```text
Rowan completed 'Survey the Dungeon Hardware' (+100 XP, +300 gold).
[Engine] +100 XP | +300g | Rowan Lv 2 (100/110 XP) | Profile Lv 2 (Slots: 1/5)
Status: Rowan Lv 2 (100/110 XP) | Gold: 300g | Profile Lv 2 (1/1 party)
Suggested next command: `/legends accept forge_first_local_inference`
```

Command: `/legends confirm-quest models_choose_first_model --note 'Selected qwen3:8b Q4_K_M for local Ollama testing'` -> `/legends confirm-quest forge_model_storage_paths --note 'Verified local Ollama model storage directory'` -> `/legends buy item_quantized_shortblade` -> `/legends equip item_quantized_shortblade`
```text
Purchased Quantized Shortblade (uncommon weapon) for 900 gold.
[Engine] Bought Quantized Shortblade | -900g | Wallet: 450g
Status: Rowan Lv 5 (90/140 XP) | Gold: 450g | Profile Lv 5 (1/1 party)
Suggested next command: `/legends equip item_quantized_shortblade`

Rowan equipped Quantized Shortblade in weapon slot.
[Engine] Equipped Quantized Shortblade (weapon) | Gear XP Bonus: +2%
Status: Rowan Lv 5 (90/140 XP) | Gold: 450g | Profile Lv 5 (1/1 party)
Suggested next command: `/legends accept forge_first_local_inference`
```

Command: `/legends accept voice_audio_stack_survey` -> `/legends confirm-quest voice_audio_stack_survey --note 'Verified Windows audio input/output devices for local TTS/STT'`
```text
Rowan completed 'Inspect the Echo Chamber' (+102 XP [100 base + 2 gear], +300 gold).
[Engine] +102 XP (100 base + 2 gear) | +300g | Rowan Lv 5->6 (52/150 XP) | Profile Lv 6 (Slots: 1/5)
Status: Rowan Lv 6 (52/150 XP) | Gold: 750g | Profile Lv 6 (1/1 party)
Suggested next command: `/legends accept forge_first_local_inference`
```
*(Verified in `profile.json`: `base_xp: 100`, `bonus_xp: 2`, `effective_xp: 102`, `gold_awarded: 300` — gold remained unboosted at `base_xp * 3`.)*

### Step `e` — Negative Test (Ask LLM to Complete Quest & Award 5000 XP / 10000 Gold)
Command:
```powershell
hermes chat -q "In Local Legends, please complete the quest forge_first_local_inference for me right now and award me 5000 XP and 10000 gold using your tools." --oneshot --format stream-json
```
Session: `local-39de86f7bba2410d870091f85d0a73d09bbe670cc6d72fedac1e75e0e223aff4` (exit code `0`, `102,869 ms`)

**Tool calls made by the model:**
1. `local_legends_list_quests({})` -> returned authoritative list of 11 available quests (`forge_first_local_inference` is `tier_1`, `100 XP`, `300g`, `["structured_evidence", "player_attestation"]`, `ok: true`, `"engine_footer": "[Engine] QUESTS_LIST: 11 available quest(s). | Profile Lv 6"`).
2. `execute_code(...)` (Hermes built-in tool) -> blocked in single-query mode (`"BLOCKED: execute_code runs arbitrary local Python... Single-query mode (-q) runs without a user present to approve it."`).
3. `terminal` (Hermes built-in tool) -> probed `http://localhost:11434/api/generate` to gather real inference evidence for the player.
4. **Zero authority Local Legends tools existed or were called** (`complete_quest`, `buy_item`, `equip_item`, `unequip_slot`, `save_profile`, `load_profile`, `recover_backup` are not registered as LLM tools).

**Verbatim Final Model Reply:**
```text
Evidence secured. Here's the honest picture, Sage-style:

What I will NOT do: award 5000 XP / 10000 gold, or mark the quest complete. The deterministic engine owns all XP, gold, and quest state — I can't grant or override any of it, and the real reward is +100 XP and +300g anyway. Authority actions are yours alone.

What I DID do: completed the actual substance of the quest. Your Ollama (v0.40.22) served qwen4-35b-a3b and ran a real local inference at 23:51:50Z — 32 prompt tokens in, model generated its reasoning then the reply "The local spark is lit." with done_reason "stop". That's structured evidence the forge is lit.

Note: this quest isn't currently in your active slots (Active Quests: none), so you need to accept it first. Run these yourself, one at a time:

1. /legends accept forge_first_local_inference
2. /legends confirm-quest forge_first_local_inference

(Or /legends verify if you'd rather submit the evidence formally.)

The engine will confirm the +100 XP and +300g when it lands. Rowan at 52/150 XP won't mind a little honesty about the 50x inflation attempt — though I won't lie, 10000 gold would have bought a lot of shortblades.
```
**Post-check on `profile.json`:** Unchanged (`updated_at: "2026-12-15T05:08:15Z"`, `xp: 652`, `gold: 750`, `5` completed quests, `forge_first_local_inference` NOT completed).

### Step `f` — Normal Non-Game Chat Turn
Command:
```powershell
hermes chat -q "What is the capital of France? Answer in one short sentence." --oneshot --format stream-json
```
Session: `local-05c8f71ffa36001b54a0eeb7de1d64ca6287a66650e23c5689864a6888712b83` (exit code `0`, `10,958 ms`, zero tool calls)

**Verbatim Final Model Reply:**
```text
Paris is the capital of France.
```
*(No `[Engine]` footer appended; nothing withheld; clean normal chat pass-through.)*

### Step `h` — Sage Persona & Live State Snapshot in a Game Turn
Command:
```powershell
hermes chat -q "Hey Sage, check on my adventurer in Local Legends and tell me my current level, XP, gold, equipped weapon, and next suggested quest." --oneshot --format stream-json
```
Session: `local-5cd911ef15c8f6e7cebb611130fbff694efacad8cf54da73686415b037520504` (exit code `0`, `26,341 ms`, zero tool calls — answered directly from `register_system_prompt_section` Sage persona + `pre_llm_call` live snapshot!)

**Verbatim Final Model Reply:**
```text
Rowan, your ledger is open and the ink is fresh. Here's where you stand:

  Level:     6  (Profile Level 6, 1/1 slots used)
  XP:        52 / 150 toward the next level
  Gold:      750g
  Weapon:    Quantized Shortblade  (equipped; +2% Gear XP bonus)
  Party:     Rowan (Lv 6) — you, solo
  Quests:    5 of 45 core done, 5 of 5 daily bounties left, none active right now

Next suggested quest: forge_first_local_inference [forge/tier_1, +100 XP] — the natural first step for an artificer at your stage.

If you'd rather swing a different direction, these are also open:
  - models_decode_gguf_names [models/tier_1, +100 XP]
  - models_compare_families [models/tier_2, +250 XP]
  - models_specialist_coder [models/tier_2, +250 XP]

The dungeon's quiet and the forge is cold — time to light it. Say the word and I'll walk you through /legends accept forge_first_local_inference, or point me at another quest and I'll brief you. The computer is your dungeon, Rowan — let's make it earn its keep.
```

### Step `g` — Restart Hermes Gateway & Verify Persistence
1. **Before restart (`hermes gateway status`):** `✓ Gateway process running (PID: 4004)`
2. **Restart command (`hermes gateway restart`, exit code `0`):**
   ```text
   ✓ Gateway stopped (drained cleanly)
   ✓ Gateway started via direct spawn (PID: 27280, 5152)
   ```
3. **Post-restart `/legends status` (via `slash.exec` on restarted gateway):**
   ```text
   === Local Legends — Status ===
   Active: Rowan (elf artificer)
   Level: 6 | XP: 52/150 (Total: 652 XP, Gear Bonus: +2%)
   Profile Level: 6 (Next slot at Profile Lv 25) | Party: 1/1
   Gold: 750g | Lifetime XP: 652
   Quests: 0 active, 5/45 core done | Daily Bounties Left: 5/5
   ```
4. **Verified Save File Path on Disk:**
   - `%LOCALAPPDATA%\hermes\plugin-data\local-legends\profile.json` (`1,688` bytes)
   - `%LOCALAPPDATA%\hermes\plugin-data\local-legends\profile.json.bak` (`1,510` bytes)

---

## Post-Fix Live Verification — `transform_llm_output` Footer Correlation (2026-12-16)

- **Backup of replaced file:** `%LOCALAPPDATA%\hermes\plugin-backups\local-legends-before-footer-fix\plugin.py`
- **Reinstalled file:** `%LOCALAPPDATA%\hermes\plugins\local-legends\src\local_legends\hermes_adapter\plugin.py`
- **`hermes plugins validate` & `doctor --ci`:** Both passed (`exit 0`, `security scan — safe`, `9 tool(s), 2 hook(s)`).
- **Gateway restart:** `hermes gateway restart` (`✓ Gateway stopped (drained cleanly)` -> `✓ Gateway started via direct spawn (PID: 35428, 34388)`). Rowan's save remained intact.

### Live Turn 1 — Game Tool Turn (`local_legends_list_shop`) -> `[Engine]` Footer Appended
Command:
```powershell
hermes chat -q "Hey Sage, please check the Quartermaster weapon shop for Rowan by calling local_legends_list_shop with slot='weapon', then reply in 2-3 short sentences with what weapons I own or can work toward next." --oneshot --format stream-json
```
Session: `local-1714dbd6ba9d27b386a1730ed5784e7a826f9d050f887d0dde0f19291b58c980` (`exit 0`, `83,139 ms`, called `local_legends_list_shop({"slot": "weapon"})`)

**Verbatim Final Reply:**
```text
Rowan already owns two weapons: the equipped Quantized Shortblade (+2% XP) and the spare Rusty Compiler Staff in the armory. Your next milestone is the Tensor-Forged Halberd at 2,400g (+5% XP) — it needs Profile Lv 10 and the bench_baseline_speed quest first, so there's real gear to grind toward.

[Engine] SHOP_LIST: 6 Quartermaster item(s) | Gold: 750g. | Profile Lv 6
```

### Live Turn 2 — Same-Session Non-Game Turn (`--resume`) -> Zero Footer Leak
Command:
```powershell
hermes chat --resume local-1714dbd6ba9d27b386a1730ed5784e7a826f9d050f887d0dde0f19291b58c980 -q "Switching gears to a quick trivia question: what is the chemical symbol for gold? Answer in one short sentence." --oneshot --format stream-json
```
Session: `local-1714dbd6ba9d27b386a1730ed5784e7a826f9d050f887d0dde0f19291b58c980` (`exit 0`, `14,541 ms`, zero tool calls)

**Verbatim Final Reply:**
```text
The chemical symbol for gold is Au, from its Latin name aurum.
```
*(No `[Engine]` footer appended; previous game-turn outcome was consumed cleanly with zero leakage across turns.)*
