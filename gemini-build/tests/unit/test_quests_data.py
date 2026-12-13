"""Registry integrity, content guarantees, and pacing tests for quests_data.py."""

from __future__ import annotations

from collections import Counter, deque

from local_legends.engine import balance
from local_legends.engine.progression import cumulative_xp_for_level
from local_legends.engine.quests_data import (
    ALL_QUESTS,
    BOUNTY_QUESTS,
    CORE_QUESTS,
    QUEST_REGISTRY,
    QuestDefinition,
)
from local_legends.engine.verifiers import SUPPORTED_EVIDENCE_KINDS

CORE_TRACKS = ("forge", "models", "voice", "plugins", "benchmark")


def _topological_order(quests: tuple[QuestDefinition, ...]) -> list[QuestDefinition]:
    """Return a deterministic topological ordering of quests (tier-first tie-break)."""
    by_id = {q.id: q for q in quests}
    in_degree = {q.id: len(q.prerequisites) for q in quests}
    dependents: dict[str, list[str]] = {q.id: [] for q in quests}
    for q in quests:
        for prereq in q.prerequisites:
            dependents[prereq].append(q.id)

    tier_rank = {"tier_1": 1, "tier_2": 2, "tier_3": 3, "bounty": 4}
    ready = sorted(
        (qid for qid, deg in in_degree.items() if deg == 0),
        key=lambda qid: (tier_rank[by_id[qid].tier], qid),
    )
    queue: deque[str] = deque(ready)
    ordered: list[QuestDefinition] = []

    while queue:
        qid = queue.popleft()
        ordered.append(by_id[qid])
        newly_ready: list[str] = []
        for dep in dependents[qid]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                newly_ready.append(dep)
        if newly_ready:
            combined = sorted(
                [*queue, *newly_ready],
                key=lambda cid: (tier_rank[by_id[cid].tier], cid),
            )
            queue = deque(combined)

    return ordered


def test_core_catalog_size_track_distribution_and_total_xp() -> None:
    assert len(CORE_QUESTS) >= 40
    assert len(BOUNTY_QUESTS) == 4
    assert len(ALL_QUESTS) == len(CORE_QUESTS) + len(BOUNTY_QUESTS)

    track_counts = Counter(q.track for q in CORE_QUESTS)
    assert set(track_counts.keys()) == set(CORE_TRACKS)
    for track in CORE_TRACKS:
        assert track_counts[track] >= 6, f"Track {track!r} must have at least 6 quests"

    total_one_time_xp = sum(q.xp_reward for q in CORE_QUESTS)
    assert total_one_time_xp >= 12_000
    assert total_one_time_xp == 13_050


def test_registry_integrity_unique_ids_valid_metadata_and_acyclic_graph() -> None:
    ids = [q.id for q in ALL_QUESTS]
    assert len(ids) == len(set(ids)), "Duplicate quest ID detected"
    assert len(QUEST_REGISTRY) == len(ALL_QUESTS)

    for quest in ALL_QUESTS:
        assert quest.id == quest.id.strip().lower()
        assert quest.title.strip()
        assert quest.track in balance.ALLOWED_QUEST_TRACKS
        assert quest.tier in balance.QUEST_TIER_XP
        assert quest.xp_reward == balance.QUEST_TIER_XP[quest.tier]
        assert quest.gold_reward == quest.xp_reward * balance.GOLD_PER_XP
        assert len(quest.verification_modes) >= 1
        assert all(m in balance.ALLOWED_VERIFICATION_MODES for m in quest.verification_modes)
        assert quest.evidence_kind in SUPPORTED_EVIDENCE_KINDS
        assert len(quest.sage_brief.strip()) >= 30

        # No invented Hermes API references in quest briefs or titles.
        lower_text = f"{quest.title} {quest.sage_brief}".lower()
        assert "hermes" not in lower_text

        for prereq_id in quest.prerequisites:
            assert prereq_id in QUEST_REGISTRY, (
                f"Quest {quest.id!r} references missing prerequisite {prereq_id!r}"
            )
            assert prereq_id != quest.id
            assert not QUEST_REGISTRY[prereq_id].repeatable

    for bounty in BOUNTY_QUESTS:
        assert bounty.track == "bounty"
        assert bounty.tier == "bounty"
        assert bounty.repeatable is True
        assert bounty.target_key_required is True
        assert bounty.prerequisites == ()

    # Prerequisite graph must be acyclic (topological sort visits every quest).
    ordered = _topological_order(ALL_QUESTS)
    assert len(ordered) == len(ALL_QUESTS)


def test_story_quests_alone_pass_profile_levels_25_and_50_on_rotation_path() -> None:
    ordered_core = _topological_order(CORE_QUESTS)
    assert len(ordered_core) == len(CORE_QUESTS)

    xp_for_pl25 = cumulative_xp_for_level(25)  # 5,160 XP (Char 1 Lv 1 -> 25)
    xp_for_pl50_rotation = 2 * cumulative_xp_for_level(25)  # 10,320 XP (Char 1 + Char 2 Lv 1 -> 25)

    cumulative = 0
    quests_to_pl25: int | None = None
    xp_at_pl25: int | None = None
    quests_to_pl50: int | None = None
    xp_at_pl50: int | None = None

    for idx, quest in enumerate(ordered_core, start=1):
        cumulative += quest.xp_reward
        if quests_to_pl25 is None and cumulative >= xp_for_pl25:
            quests_to_pl25 = idx
            xp_at_pl25 = cumulative
        if quests_to_pl50 is None and cumulative >= xp_for_pl50_rotation:
            quests_to_pl50 = idx
            xp_at_pl50 = cumulative

    assert quests_to_pl25 is not None and xp_at_pl25 is not None
    assert quests_to_pl50 is not None and xp_at_pl50 is not None
    assert xp_at_pl25 >= xp_for_pl25
    assert xp_at_pl50 >= xp_for_pl50_rotation
    # Confirm significant headroom remains past Profile Level 50 with zero bounties.
    assert cumulative > xp_for_pl50_rotation
    assert quests_to_pl50 < len(CORE_QUESTS)
