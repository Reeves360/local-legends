"""End-to-end zero-LLM text-command smoke test for Milestone 7.

Exercises the full game loop purely via namespaced `/legends ...` commands and
`dispatch` using an isolated `tmp_path` save directory:
- Create character -> accept & complete quests (evidence + attestation) ->
  earn gold -> buy & equip gear (verifying boosted XP & unboosted gold) ->
  save -> reload into a fresh Profile -> continue completing catalog quests
  until Profile Level 25 unlocks Party Slot 2 -> recruit second character ->
  switch active -> complete quest on Character 2 -> save & reload cleanly.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from local_legends.engine.commands import execute_command
from local_legends.engine.models import Profile
from local_legends.engine.party import profile_level, unlocked_slots_for_profile
from local_legends.engine.quests_data import CORE_QUESTS
from tests.unit.test_quests_data import _topological_order


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current

    def tick(self, minutes: int = 5) -> None:
        self.current = self.current + timedelta(minutes=minutes)


def test_zero_llm_text_command_end_to_end_smoke_reaches_party_slot_2(tmp_path: Path) -> None:
    clock = FakeClock(datetime(2026, 12, 10, 20, 0, 0, tzinfo=timezone.utc))
    rng = random.Random(2026)
    save_dir = tmp_path / "e2e_saves"

    prof = Profile(
        profile_id="prof_e2e",
        created_at="2026-12-10T20:00:00Z",
        updated_at="2026-12-10T20:00:00Z",
    )

    # 1. Create Character 1 via pure text command.
    res_create = execute_command(
        prof,
        '/legends create --name "Lyra Star" --class artificer --ancestry elf '
        '--gender female --height tall --hair "silver braided"',
        clock=clock,
        rng=rng,
        save_dir=save_dir,
    )
    assert res_create.ok is True
    c1_id = prof.characters[0].id
    assert prof.active_character_id == c1_id
    assert prof.characters[0].level == 1

    # 2. Inspect status, sheet, party, quests, and shop via text commands.
    assert execute_command(prof, "/legends status", clock=clock).ok is True
    assert execute_command(prof, "/legends sheet", clock=clock).ok is True
    assert execute_command(prof, "/legends party", clock=clock).ok is True
    assert execute_command(prof, "/legends quests forge", clock=clock).ok is True
    assert execute_command(prof, "/legends shop weapon", clock=clock).ok is True

    # 3. Accept and complete quests via structured evidence (/legends verify) and attestation (/legends confirm-quest).
    clock.tick()
    assert execute_command(prof, "/legends accept forge_hardware_recon", clock=clock).ok is True
    res_hw = execute_command(
        prof,
        "/legends verify forge_hardware_recon ram_gb=16 compute_backend=cpu vram_gb=0",
        clock=clock,
    )
    assert res_hw.ok is True
    assert prof.characters[0].xp == 100
    assert prof.characters[0].level == 2
    assert prof.gold == 300

    clock.tick()
    res_harness = execute_command(
        prof,
        '/legends verify forge_install_harness harness_or_tool=ollama output_snippet="ollama version is 0.5.7"',
        clock=clock,
    )
    assert res_harness.ok is True
    assert prof.gold == 600

    clock.tick()
    res_model = execute_command(
        prof,
        '/legends verify models_choose_first_model model_name="qwen2.5:3b" quantization=Q4_K_M size_gb=2.0',
        clock=clock,
    )
    assert res_model.ok is True
    assert prof.gold == 900

    # 4. Buy and equip uncommon weapon (+2% XP) for 900g via text commands!
    clock.tick()
    res_buy = execute_command(prof, "/legends buy item_quantized_shortblade", clock=clock)
    assert res_buy.ok is True
    assert prof.gold == 0

    res_eq = execute_command(prof, "/legends equip item_quantized_shortblade", clock=clock)
    assert res_eq.ok is True
    assert prof.characters[0].equipped.weapon == "item_quantized_shortblade"

    # Complete a Tier-1 quest with +2% gear: 100 + 2 = 102 XP, unboosted gold = 300g!
    clock.tick()
    res_first = execute_command(
        prof,
        '/legends confirm-quest forge_first_local_inference --note "Ran first local prompt on CPU cleanly."',
        clock=clock,
    )
    assert res_first.ok is True
    assert res_first.data["base_xp"] == 100
    assert res_first.data["bonus_xp"] == 2
    assert res_first.data["effective_xp"] == 102
    assert res_first.data["gold_awarded"] == 300
    assert prof.gold == 300

    # 5. Save via `/legends save` and reload into a brand-new Profile object via `/legends load`.
    res_save = execute_command(prof, "/legends save", clock=clock, save_dir=save_dir)
    assert res_save.ok is True

    fresh_prof = Profile(
        profile_id="prof_placeholder",
        created_at="2026-12-10T20:00:00Z",
        updated_at="2026-12-10T20:00:00Z",
    )
    res_load = execute_command(fresh_prof, "/legends load", clock=clock, save_dir=save_dir)
    assert res_load.ok is True
    assert fresh_prof == prof

    # 6. Continue completing real catalog quests in topological order until Profile Level 25 unlocks Party Slot 2!
    ordered_core = _topological_order(CORE_QUESTS)
    slot_2_unlocked = False
    for quest in ordered_core:
        if quest.id in fresh_prof.completed_quests:
            continue
        clock.tick()
        res_q = execute_command(
            fresh_prof,
            f'/legends confirm-quest {quest.id} --note "Completed {quest.id} on local setup."',
            clock=clock,
            save_dir=save_dir,
        )
        assert res_q.ok is True, f"Failed completing {quest.id}: {res_q}"
        if unlocked_slots_for_profile(fresh_prof) >= 2:
            slot_2_unlocked = True
            break

    assert slot_2_unlocked is True
    assert profile_level(fresh_prof) >= 25
    assert unlocked_slots_for_profile(fresh_prof) == 2

    # 7. Recruit second party member via pure text command -> bumps Profile Level by +1!
    pl_before_recruit = profile_level(fresh_prof)
    clock.tick()
    res_c2 = execute_command(
        fresh_prof,
        '/legends create --name "Bram Stone" --class scholar --ancestry dwarf --facial-hair "braided beard"',
        clock=clock,
        rng=rng,
        save_dir=save_dir,
    )
    assert res_c2.ok is True
    assert len(fresh_prof.characters) == 2
    c2_id = fresh_prof.characters[1].id
    assert fresh_prof.characters[1].level == 1
    assert fresh_prof.characters[1].xp == 0
    assert profile_level(fresh_prof) == pl_before_recruit + 1

    # 8. Switch active character to Character 2 via `/legends switch`, complete one more quest, save & reload.
    clock.tick()
    res_sw = execute_command(fresh_prof, f"/legends switch {c2_id}", clock=clock)
    assert res_sw.ok is True
    assert fresh_prof.active_character_id == c2_id

    c1_xp_before = fresh_prof.characters[0].xp
    next_quest = next(q for q in ordered_core if q.id not in fresh_prof.completed_quests)
    clock.tick()
    res_c2_quest = execute_command(
        fresh_prof,
        f'/legends confirm-quest {next_quest.id} --note "Bram completed {next_quest.id} locally."',
        clock=clock,
    )
    assert res_c2_quest.ok is True
    assert fresh_prof.characters[0].xp == c1_xp_before  # Character 1 untouched!
    assert fresh_prof.characters[1].xp > 0
    assert fresh_prof.characters[1].level >= 2

    # Final save and reload into fresh Profile confirms full multi-character persistence.
    assert execute_command(fresh_prof, "/legends save", clock=clock, save_dir=save_dir).ok is True
    final_prof = Profile(
        profile_id="prof_final_placeholder",
        created_at="2026-12-10T20:00:00Z",
        updated_at="2026-12-10T20:00:00Z",
    )
    assert execute_command(final_prof, "/legends load", clock=clock, save_dir=save_dir).ok is True
    assert final_prof == fresh_prof
    assert final_prof.active_character_id == c2_id
