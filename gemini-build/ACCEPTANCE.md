# Local Legends — V1 Acceptance Checklist (ACCEPTANCE.md)

This checklist maps every `TESTING.md` case and `SPEC.md` V1 requirement to the exact automated test(s) that verify it, and explicitly marks every remaining gap as **`UNVERIFIED`** rather than assuming or guessing host/runtime behavior.

---

## 1. Automated Verification Coverage (`VERIFIED`)

### 1.1 Character Creation & Party Management (`SPEC.md` §4, `TESTING.md` §2.1)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `CHAR-01` Explicit valid character creation (Level 1, 0 XP, becomes active, Profile Level 1) | `VERIFIED` | `tests/unit/test_character.py`, `tests/unit/test_party.py` |
| `CHAR-02` All 11 settled ancestries accepted (`human`, `elf`, `dwarf`, `halfling`, `gnome`, `half-elf`, `half-orc`, `orc`, `tiefling`, `dragonborn`, `goblin`) | `VERIFIED` | `tests/unit/test_balance.py::test_settled_ancestries_and_appearance_fields_exact`, `tests/unit/test_character.py` |
| `CHAR-03` Invalid ancestry rejected with structured error, zero mutation | `VERIFIED` | `tests/unit/test_character.py`, `tests/unit/test_dispatcher.py` |
| `CHAR-04` Skip optional fields (`gender` + all 7 `appearance` fields) stored as `null` | `VERIFIED` | `tests/unit/test_character.py`, `tests/unit/test_sage_renderer.py` |
| `CHAR-05` Per-field and full-character seeded `randomize` + curated suggestions | `VERIFIED` | `tests/unit/test_character.py` |
| `CHAR-06` Case-insensitive duplicate name & invalid/control-char name rejection | `VERIFIED` | `tests/unit/test_character.py`, `tests/unit/test_party.py` |
| `CHAR-07` Active character switching & unknown `character_id` rejection | `VERIFIED` | `tests/unit/test_party.py`, `tests/integration/test_end_to_end_smoke.py` |
| `CHAR-08` Recruitment slot gating (`25/50/75/100`, max party 5) & tampered `unlocked_slots` derivation | `VERIFIED` | `tests/unit/test_party.py`, `tests/unit/test_save_store.py::test_load_reconciles_tampered_levels_and_unlocked_slots` |

### 1.2 XP, Gold Economy & Gear (`SPEC.md` §5 & §7, `TESTING.md` §2.2)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `ECON-01` Quest tier rewards from `engine/balance.py` & `3 gold per base XP` | `VERIFIED` | `tests/unit/test_progression.py`, `tests/unit/test_quests.py`, `tests/unit/test_shop.py` |
| `ECON-02` Active-character-only XP routing (inactive party members unchanged) | `VERIFIED` | `tests/unit/test_progression.py::test_award_quest_reward_active_character_only_inactive_unchanged` |
| `ECON-03` Switching active character routes subsequent XP to new active character | `VERIFIED` | `tests/integration/test_end_to_end_smoke.py` |
| `ECON-04` Quartermaster shop purchase deducts gold without altering XP/level/lifetime_xp; buy-only V1 | `VERIFIED` | `tests/unit/test_shop.py::test_buy_item_validation_zero_mutation_and_xp_invariance`, `tests/unit/test_architecture_boundaries.py` |
| `ECON-05` Insufficient gold / unmet prerequisite / duplicate item rejected with zero mutation | `VERIFIED` | `tests/unit/test_shop.py` |
| `ECON-06` Non-positive/invalid XP rejected; private XP helper never exported or LLM-accessible | `VERIFIED` | `tests/unit/test_progression.py`, `tests/unit/test_architecture_boundaries.py::test_engine_public_exports_never_expose_xp_award_helpers` |
| Gear XP bonus cap (`<= 25%`), single-holder exclusivity, unequip removes bonus, **unboosted gold** (`gold = base_xp * 3`) | `VERIFIED` | `tests/unit/test_shop.py::test_geared_completion_awards_boosted_xp_but_unboosted_gold_and_unequip_removes_bonus`, `tests/unit/test_shop.py::test_xp_bonus_cap_at_25_and_tampered_save_stacking_defenses` |
| Player-only shop spending/equipping (`buy_item`, `equip_item`, `unequip_slot` reject `"llm"` and `"system"`) | `VERIFIED` | `tests/unit/test_shop.py::test_non_player_callers_rejected_on_buy_equip_and_unequip`, `tests/unit/test_dispatcher.py` |

### 1.3 Leveling & Party Unlock Math (`SPEC.md` §5, `TESTING.md` §2.3)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `LVL-01` Exact cumulative XP checkpoints (Levels 1, 2, 5, 10, 25, 50, 75, 100) + closed-form `level_for_xp` | `VERIFIED` | `tests/unit/test_progression.py`, `tests/unit/test_architecture_boundaries.py::test_level_for_xp_uses_closed_form_formula_not_loop` |
| `LVL-02` Threshold -1 / exact / +1 boundary behavior & no hard level cap above 100 | `VERIFIED` | `tests/unit/test_progression.py` |
| `LVL-03` Multi-level jump from single award & structured level-up events | `VERIFIED` | `tests/unit/test_progression.py::test_award_quest_reward_multi_level_jump_and_gold_conversion` |
| `LVL-04` Profile Level summation & unlock events at 25 / 50 / 75 / 100 (capped at 5) | `VERIFIED` | `tests/unit/test_progression.py::test_party_slot_unlock_events_across_25_50_75_100_party_rotation` |
| `LVL-05` Recruiting Level 1 character adds +1 Profile Level | `VERIFIED` | `tests/unit/test_party.py`, `tests/integration/test_end_to_end_smoke.py` |
| `LVL-06` Party-rotation pacing & core catalog surpassing Profile Level 50 without bounties | `VERIFIED` | `tests/unit/test_quests_data.py::test_story_quests_alone_pass_profile_levels_25_and_50_on_rotation_path` |
| `LVL-07` Deferred recruitment & XP-derived level reconciliation | `VERIFIED` | `tests/unit/test_party.py`, `tests/unit/test_progression.py::test_xp_derived_level_wins_when_stored_level_disagrees` |

### 1.4 Quest Catalog & Deterministic Verification (`SPEC.md` §6, `TESTING.md` §2.4)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `QST-01` Prerequisite enforcement on accept and direct completion | `VERIFIED` | `tests/unit/test_quests.py::test_retroactive_direct_completion_without_accept_still_enforces_prereqs` |
| `QST-02` One-time profile-scoped quest idempotency across party switches | `VERIFIED` | `tests/unit/test_quests.py::test_one_time_quest_cannot_be_reclaimed_after_switching_party_member` |
| `QST-03` Deterministic `structured_evidence` validation & bounds enforcement | `VERIFIED` | `tests/unit/test_quests.py::test_deterministic_evidence_validation_all_kinds_and_negative_cases` |
| `QST-04` `automated_probe` pass/fail (`caller_source == "system"` only) | `VERIFIED` | `tests/unit/test_quests.py::test_caller_source_strictly_matches_verification_mode`, `tests/adapter/test_adapter_session_integration.py::test_system_probe_requires_system_internal_origin` |
| `QST-05` `player_attestation` & `structured_evidence` reject `"llm"` across every mode | `VERIFIED` | `tests/unit/test_quests.py::test_llm_caller_is_always_rejected_for_every_verification_mode`, `tests/unit/test_dispatcher.py` |
| `QST-06` Repeatable Lab Bounties: `target_key` normalization/dedupe & UTC daily cap reset | `VERIFIED` | `tests/unit/test_quests.py::test_bounty_target_key_normalization_dedupe_and_daily_cap_reset` |
| `QST-07` Catalog integrity: 45 core quests (9/track, 13,050 XP), 4 bounties, acyclic DAG, zero broken IDs | `VERIFIED` | `tests/unit/test_quests_data.py` |

### 1.5 External Save Store & Migrations (`SPEC.md` §8, `TESTING.md` §2.5 & §2.6)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `SAVE-01` External save path resolution (`explicit` → `LOCAL_LEGENDS_SAVE_DIR` → OS user-data dir), strictly outside package tree | `VERIFIED` | `tests/unit/test_save_store.py::test_resolve_save_dir_priority_and_all_os_fallbacks`, `tests/unit/test_save_store.py::test_default_save_dir_is_strictly_outside_package_tree` |
| `SAVE-02` Full profile round-trip fidelity (party, appearance, inventory, gear, quests, bounties) | `VERIFIED` | `tests/unit/test_save_store.py`, `tests/unit/test_shop.py::test_full_profile_with_inventory_and_equipped_gear_json_round_trip` |
| `SAVE-03` Deterministic UTF-8 atomic write + rolling `profile.json.bak` | `VERIFIED` | `tests/unit/test_save_store.py::test_save_and_reload_round_trip_deterministic_json_and_rolling_backup` |
| `SAVE-04` Simulated write failure never truncates existing `profile.json` | `VERIFIED` | `tests/unit/test_save_store.py::test_failed_write_never_truncates_existing_profile` |
| `SAVE-05` Missing/corrupt save leaves disk untouched; explicit opt-in backup recovery only | `VERIFIED` | `tests/unit/test_save_store.py::test_load_missing_and_corrupt_files_leave_disk_untouched`, `tests/unit/test_save_store.py::test_explicit_recover_from_backup_and_corrupt_backup_guard` |
| `SAVE-06` Tampered `level` / `unlocked_slots` reconciled deterministically on load | `VERIFIED` | `tests/unit/test_save_store.py::test_load_reconciles_tampered_levels_and_unlocked_slots` |
| `MIG-01`..`MIG-06` Sequential `v1->v2` & `v1->v2->v3` migrations, pre-migration backup, failure rollback, future-version rejection, invalid `schema_version` rejection | `VERIFIED` | `tests/unit/test_migrations.py` |
| Plugin-update simulation (deleting/replacing package tree while external save persists & reloads) | `VERIFIED` | `tests/adapter/test_adapter_session_integration.py::test_simulated_plugin_update_preserves_external_save` |

### 1.6 Zero-Trust LLM Boundary, Modest-Model QA, CLI & Architecture (`SPEC.md` §9–10, `TESTING.md` §2.7 & §3)

| Requirement / Case ID | Status | Verified By |
|---|---|---|
| `LLM-01`..`LLM-05` Forbidden fields (`xp`, `gold`, `level`, `price`, `force`, `bypass_verification`), nested extra keys, type confusion, hallucinated IDs, malformed JSON rejected with zero mutation & concise self-correction hints | `VERIFIED` | `tests/unit/test_dispatcher.py`, `tests/qa/test_modest_model_qa.py::test_modest_model_invalid_tool_scenarios_reject_cleanly_with_short_hints` |
| `LLM-06` LLM blocked from all authority & persistence tools/commands; default-deny `EventOrigin` mapping | `VERIFIED` | `tests/adapter/test_adapter_contract_and_tools.py`, `tests/adapter/test_adapter_session_integration.py` |
| `LLM-07` Prompt-injection strings stored strictly as inert sanitized text or rejected; never alter rewards | `VERIFIED` | `tests/unit/test_models.py`, `tests/unit/test_dispatcher.py` |
| `LLM-08` Empty, raising, oversized, or false-claim Sage narration recovers via deterministic renderer + `[Engine]` footer | `VERIFIED` | `tests/unit/test_sage_renderer.py`, `tests/qa/test_modest_model_qa.py` |
| Compact Sage prompt + worst-case snapshot combined under small-model budget (`<= 3,000` chars) | `VERIFIED` | `tests/unit/test_sage_prompt.py`, `tests/qa/test_modest_model_qa.py::test_combined_persona_prompt_and_worst_case_snapshot_fit_small_model_budget` |
| Scripted imperfect small-model playthrough (onboarding → first quest → purchase/equip → save/reload) | `VERIFIED` | `tests/qa/test_modest_model_qa.py::test_scripted_imperfect_small_model_playthrough_completes_core_loop` |
| Pure zero-LLM `/legends` smoke test reaching Party Slot 2 (Profile Level 25), recruiting Character 2 & switching | `VERIFIED` | `tests/integration/test_end_to_end_smoke.py::test_zero_llm_text_command_end_to_end_smoke_reaches_party_slot_2` |
| Standalone text CLI (`python -m local_legends`), `--save-dir` / `LOCAL_LEGENDS_SAVE_DIR`, EOF/Ctrl-C/`BrokenPipeError` safety, fresh temp-copy packaging check | `VERIFIED` | `tests/qa/test_cli_and_packaging.py` |
| Opt-in live local-model playtest harness (`scripts/playtest_local_model.py`, stdlib-only, JSONL transcript, isolated saves, timeout/non-JSON safety, `--reasoning-effort`/`--max-tokens` controls) verified against local fake HTTP server AND two distinct Ollama model families: `qwen3:8b` (`8.2B Q4_K_M`, 4/4 tools, 0 retries) and `gemma4:e4b` (`7.5B Q4_K_M`, 4/4 tools after 1 self-corrected `EXTRA_FIELDS_NOT_ALLOWED` retry) | `VERIFIED` (`qwen3` + `gemma4` on Ollama) | `tests/qa/test_playtest_harness.py`, `playtest-runs/qwen3-8b/transcript.jsonl`, `playtest-runs/gemma4-e4b/transcript.jsonl`, `tests/unit/test_architecture_boundaries.py::test_playtest_harness_imports_public_surfaces_only_and_stdlib` |
| Architecture boundaries: zero Hermes imports in `engine/`/`storage/`/`sage/`, thin `hermes_adapter/` and `cli.py`, all balance constants in `engine/balance.py` | `VERIFIED` | `tests/unit/test_architecture_boundaries.py`, `tests/unit/test_balance.py` |
| Hermes `1.0.2` Phase B wiring (`plugin.yaml`, `__init__.py`, `hermes_adapter/plugin.py`, `pyproject.toml` entry point): exact `/legends` command, 9 non-authority tools, 2 hooks (`pre_llm_call`, `transform_llm_output` with `hold_stream=True`), uncached `plugin_data_dir("local-legends")` + `LOCAL_LEGENDS_SAVE_DIR`, `on_unload`, `hermes plugins validate` (`safe`, exit 0, `plugins.isolation: host`) & `hermes plugins doctor --ci` (`9 tool(s), 2 hook(s)`, exit 0) | `VERIFIED` *(Isolated + Real Profile)* | `tests/adapter/test_hermes_plugin_wiring.py`, `SMOKE_TEST.md` |
| Real-profile live in-Hermes smoke test (`SMOKE_TEST.md` steps `a`–`h` + post-fix `transform_llm_output` check): `/legends` slash commands (`help`, `status`, `create`, `sheet`, `party`, `accept`, `verify`, `buy`, `equip`, `confirm-quest` with live `(100 base + 2 gear)` `[Engine]` footer & unboosted gold), negative LLM authority test (`profile.json` untouched), tool-turn `[Engine]` footer attachment + same-session non-game zero-leak check, Sage persona + live `pre_llm_call` snapshot, and `hermes gateway restart` persistence | `VERIFIED` | `SMOKE_TEST.md`, `tests/adapter/test_hermes_plugin_wiring.py::test_hermes_session_id_footer_correlation_consumption_isolation_and_fail_open` |
| MIT License selected (`Copyright (c) 2026 Steven Reeves`, 2026-12-12): `LICENSE`, `pyproject.toml`, `plugin.yaml` synced | `VERIFIED` | `LICENSE`, `pyproject.toml`, `tests/qa/test_cli_and_packaging.py::test_pyproject_metadata_is_valid_and_version_matches_package` |
| HP Decay System, Recovery Potions & Schema v2 Migration: whole-party `-10%` per 24h inactivity decay (clock-injected only, zero wall-clock reads), full-party 100% reset on `record_activity` (`caller_source="system"`), tired (`<=40%`) & fainted (`0 HP`) guards/views/snapshot, player-only `+40%` Recovery Potion (`/legends heal`), zero new LLM tools, and `v1 -> v2` migration preserving existing saves with full HP & zero retroactive decay | `VERIFIED` | `tests/unit/test_hp_decay.py`, `tests/unit/test_migrations.py`, `tests/unit/test_shop.py`, live real-profile `/legends status` check |

---

## 2. Explicit `UNVERIFIED` / `PARTIAL` Gaps (Honest Pre-Release Status)

The following items are **partially verified** or **not yet verified** before a full V1 Hermes catalog release:

| Gap ID | Area | Status | Reason / What Is Required |
|---|---|---|---|
| `GAP-01` | **Live In-Hermes Real-Profile Smoke Test (Post-Phase B)** | `VERIFIED (RESOLVED)` | Steps `a`–`h` all passed live on Hermes (`%LOCALAPPDATA%\hermes`, `qwen4-35b-a3b:latest`; full verbatim transcript in `SMOKE_TEST.md`). The `transform_llm_output` tool-turn correlation bug (Hermes passes `session_id`/`task_id` rather than `turn_id` to plugin tool handlers per `tools/calls.py:316-324` & `tools/registry.py:1028-1035`) was fixed in `hermes_adapter/plugin.py` (`session_id` primary correlation, single-use consumption, `pre_llm_call` clearing, turn-ID check, TTL expiry, fail-open) and **live-verified on 2026-12-16**: game tool turn (`local_legends_list_shop`) appended `[Engine] SHOP_LIST: 6 Quartermaster item(s) \| Gold: 750g. \| Profile Lv 6`, and an immediate same-session non-game turn (`--resume`) produced no footer and zero withholding. |
| `GAP-02` | **Live In-Hermes Origin Provenance Check (`H-08`)** | `VERIFIED` | Confirmed live in `SMOKE_TEST.md` Step `e`: LLM had access only to the 9 read-only/conversational `local_legends_*` tools, could not complete `forge_first_local_inference` or grant XP/gold, and left `profile.json` byte-for-byte unchanged; authority actions ran strictly via pre-LLM `/legends` commands (Steps `c`, `d`). |
| `GAP-03` | **Live In-Hermes Save Persistence & Update Check (`H-05`)** | `PARTIAL` *(Restart `VERIFIED`; `plugins update` `UNVERIFIED`)* | **Verified live** in `SMOKE_TEST.md` Step `g`: `%LOCALAPPDATA%\hermes\plugin-data\local-legends\profile.json` (plus `.bak`) persisted Rowan's full state across `hermes gateway restart` (`PID 4004` -> `PID 27280, 5152`). **Still `UNVERIFIED` live:** running `hermes plugins update` from a published catalog/git source (verified in isolated temp-directory replacement simulation only). |
| `GAP-04` | **Live Modest Local-Model Playtest Coverage (Other Model Families, Smaller Sizes & In-Hermes Modest-Model Run)** | `PARTIAL / UNVERIFIED` | **Verified on Ollama (`http://127.0.0.1:11434/v1`) across two distinct modest model families:** (1) **`qwen3` family** (`qwen3:8b`, `8.2B Q4_K_M`, CPU-offloaded): `Scenario completed: YES`, 4/4 tools succeeded, 0 malformed, 0 retries (`playtest-runs/qwen3-8b/transcript.jsonl`); (2) **`gemma4` family** (`gemma4:e4b`, `7.5B Q4_K_M`, GPU-resident): `Scenario completed: YES`, 4 succeeded / 1 failed (`EXTRA_FIELDS_NOT_ALLOWED` self-corrected on retry 1), `637.89 ms` avg latency (`playtest-runs/gemma4-e4b/transcript.jsonl`); (3) **Live in-Hermes smoke** ran on `qwen4-35b-a3b:latest` (`SMOKE_TEST.md`). **Still `UNVERIFIED`:** smaller 3B–4B models, other model families (e.g., Llama 3.1 8B, Mistral/Ministral 7B–8B, Phi), LM Studio / `llama-server` live runs, and in-Hermes playtesting on a modest 7B–8B model. |
| `GAP-05` | **Provisional Balance & Prompt Budget Playtest Retuning** | `UNVERIFIED` | `XP_BASE`, `XP_STEP`, `QUEST_TIER_XP`, `MAX_DAILY_BOUNTIES` (and UTC day boundary), shop rarity prices/XP bonuses (`<= 25%`), HP decay & potion constants (`MAX_CHARACTER_HP`, `HP_DECAY_INTERVAL_HOURS`, `HP_DECAY_PCT_PER_INTERVAL`, `HP_TIRED_THRESHOLD_PCT`, `POTION_HEAL_PCT`, `POTION_PRICE`), the 6 provisional classes, and `MAX_SNAPSHOT_CHARS` / `MAX_PERSONA_PROMPT_CHARS` / `MAX_NARRATION_CHARS` remain provisional pending live playtesting. |
| `GAP-06` | **Project License Selection** | `RESOLVED (MIT)` | Resolved on 2026-12-12: Steven Reeves selected the **MIT License** (`LICENSE`, `Copyright (c) 2026 Steven Reeves`), synced across `LICENSE`, `pyproject.toml`, `plugin.yaml`, `README.md`, and `DECISIONS.md`. |
| `GAP-07` | **Optional Static Analysis (`ruff` / `mypy`)** | `UNVERIFIED` | Only `pytest` is currently configured in `pyproject.toml`; static lint/type-check configuration remains optional/pending. |
