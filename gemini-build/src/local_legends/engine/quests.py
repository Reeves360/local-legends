"""Deterministic quest lifecycle, caller-source guards, and bounty tracking.

Security & Authority Guarantees:
- No public function accepts an `xp`, `gold`, or `level` amount.
- Rewards are looked up strictly from `balance.QUEST_TIER_XP[quest.tier]` and
  applied exclusively through the private `progression._award_quest_reward` helper.
- `caller_source == "llm"` is ALWAYS rejected for quest completion across EVERY
  verification mode. The LLM must never submit evidence or attest on the
  player's behalf.
- `structured_evidence` and `player_attestation` require `caller_source == "player"`.
- `automated_probe` requires `caller_source == "system"` with a `probe_result`.
- Direct completion without prior `accept_quest` is allowed (retroactive credit),
  while prerequisites remain strictly enforced.

Daily Bounty Cap Boundary (Provisional):
- Counted by UTC calendar date (`YYYY-MM-DD` after converting timestamps to UTC)
  against `balance.MAX_DAILY_BOUNTIES` using an injectable clock. Using UTC
  calendar day is provisional and may be adjusted to player-local timezone once
  host preferences are introduced.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from typing import Any

from local_legends.engine import balance
from local_legends.engine.models import (
    ActionResult,
    ActiveQuest,
    BountyRecord,
    CompletedQuestRecord,
    EngineEvent,
    ModelValidationError,
    Profile,
)
from local_legends.engine.party import get_active_character
from local_legends.engine.progression import _award_quest_reward
from local_legends.engine.quests_data import (
    ALL_QUESTS,
    QuestDefinition,
    get_quest,
)
from local_legends.engine.verifiers import verify_quest_submission

Clock = Callable[[], datetime]
_WHITESPACE_RUN = re.compile(r"\s+")


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


def _now_utc(clock: Clock | None) -> datetime:
    current = (clock or _default_clock)()
    if not isinstance(current, datetime) or current.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime.")
    return current.astimezone(timezone.utc)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def normalize_target_key(raw_key: str) -> str:
    """Normalize a repeatable bounty target_key for deterministic deduplication.

    Trims leading/trailing whitespace, collapses internal whitespace runs to a
    single space, and applies `.casefold()`. Rejects non-strings, control
    characters, blank strings, and strings exceeding `balance.MAX_ID_LENGTH`.
    """
    if not isinstance(raw_key, str):
        raise ModelValidationError(
            "target_key must be a string.",
            code="INVALID_TARGET_KEY",
            field="target_key",
        )
    if _has_control_chars(raw_key):
        raise ModelValidationError(
            "target_key must not contain control characters.",
            code="INVALID_CHARACTERS",
            field="target_key",
        )
    collapsed = _WHITESPACE_RUN.sub(" ", raw_key.strip()).casefold()
    if not collapsed:
        raise ModelValidationError(
            "target_key must not be empty or whitespace-only.",
            code="INVALID_TARGET_KEY",
            field="target_key",
        )
    if len(collapsed) > balance.MAX_ID_LENGTH:
        raise ModelValidationError(
            f"target_key must be at most {balance.MAX_ID_LENGTH} character(s).",
            code="TOO_LONG",
            field="target_key",
        )
    return collapsed


def _utc_date_of_iso(timestamp: str) -> date:
    return datetime.fromisoformat(timestamp).astimezone(timezone.utc).date()


def count_bounties_on_utc_date(profile: Profile, target_date: date) -> int:
    """Count completed repeatable bounties falling on a specific UTC calendar date."""
    return sum(
        1
        for rec in profile.bounty_completions
        if _utc_date_of_iso(rec.completed_at) == target_date
    )


def _missing_prerequisites(profile: Profile, quest: QuestDefinition) -> list[str]:
    return [
        prereq_id
        for prereq_id in quest.prerequisites
        if prereq_id not in profile.completed_quests
    ]


def get_available_quests(
    profile: Profile,
    *,
    track: str | None = None,
) -> list[QuestDefinition]:
    """Return quests currently eligible for the player.

    - One-time quests: included iff not yet completed and all prerequisites are met.
    - Repeatable bounty templates: always listed (when their prerequisites are met),
      carrying `target_key_required=True`.
    """
    if not isinstance(profile, Profile):
        raise ModelValidationError(
            "profile must be a Profile instance.",
            code="INVALID_PROFILE",
            field="profile",
        )
    if track is not None:
        if not isinstance(track, str) or track not in balance.ALLOWED_QUEST_TRACKS:
            raise ModelValidationError(
                f"Invalid track {track!r}. Allowed: {', '.join(balance.ALLOWED_QUEST_TRACKS)}.",
                code="INVALID_TRACK",
                field="track",
            )

    available: list[QuestDefinition] = []
    for quest in ALL_QUESTS:
        if track is not None and quest.track != track:
            continue
        if not quest.repeatable and quest.id in profile.completed_quests:
            continue
        if _missing_prerequisites(profile, quest):
            continue
        available.append(quest)
    return available


def accept_quest(
    profile: Profile,
    quest_id: str,
    *,
    clock: Clock | None = None,
) -> ActionResult:
    """Accept a quest into `profile.active_quests`.

    Validates fully before mutating state so any failure leaves `profile` unchanged.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    if not isinstance(quest_id, str) or not quest_id.strip():
        return ActionResult(
            ok=False,
            code="UNKNOWN_QUEST_ID",
            message="quest_id must be a non-empty string.",
        )

    quest = get_quest(quest_id)
    if quest is None:
        return ActionResult(
            ok=False,
            code="UNKNOWN_QUEST_ID",
            message=f"Unknown quest ID {quest_id!r}.",
        )

    if not quest.repeatable and quest.id in profile.completed_quests:
        return ActionResult(
            ok=False,
            code="ALREADY_COMPLETED",
            message=f"Quest {quest.id!r} has already been completed.",
        )

    if any(active.quest_id == quest.id for active in profile.active_quests):
        return ActionResult(
            ok=False,
            code="ALREADY_ACTIVE_QUEST",
            message=f"Quest {quest.id!r} is already active.",
        )

    missing = _missing_prerequisites(profile, quest)
    if missing:
        return ActionResult(
            ok=False,
            code="PREREQUISITE_NOT_MET",
            message=f"Quest {quest.id!r} requires completing: {', '.join(missing)}.",
            data={"missing_prerequisites": missing},
        )

    try:
        now = _now_utc(clock)
    except ValueError as exc:
        return ActionResult(ok=False, code="INVALID_CLOCK", message=str(exc))

    iso_now = _format_utc_iso(now)
    profile.active_quests.append(ActiveQuest(quest_id=quest.id, started_at=iso_now))
    profile.updated_at = iso_now

    event = EngineEvent(
        event_type="QUEST_ACCEPTED",
        message=f"Accepted quest: {quest.title} ({quest.id}).",
        data={
            "quest_id": quest.id,
            "title": quest.title,
            "track": quest.track,
            "tier": quest.tier,
            "target_key_required": quest.target_key_required,
        },
    )
    return ActionResult(
        ok=True,
        code="QUEST_ACCEPTED",
        message=event.message,
        events=(event,),
        data=dict(event.data),
    )


def complete_quest(
    profile: Profile,
    quest_id: str,
    *,
    verification_mode: str,
    caller_source: str,
    evidence: Mapping[str, Any] | None = None,
    probe_result: Mapping[str, Any] | None = None,
    target_key: str | None = None,
    clock: Clock | None = None,
) -> ActionResult:
    """Verify and complete a quest or repeatable bounty deterministically.

    - Direct completion without calling `accept_quest` first is allowed
      (retroactive credit for existing setups), while prerequisites are always
      enforced.
    - `caller_source == "llm"` is ALWAYS rejected across every verification mode.
    - `structured_evidence` and `player_attestation` require `caller_source == "player"`.
    - `automated_probe` requires `caller_source == "system"` with a `probe_result`.
    - No XP, gold, or level amount is accepted; rewards flow strictly from
      `balance.QUEST_TIER_XP[quest.tier]` through `progression._award_quest_reward`.
    - Failed calls leave `profile` 100% unchanged.
    """
    if not isinstance(profile, Profile):
        return ActionResult(
            ok=False,
            code="INVALID_PROFILE",
            message="Expected a valid Profile instance.",
        )

    if not profile.characters:
        return ActionResult(
            ok=False,
            code="EMPTY_PARTY",
            message="Cannot complete a quest when the party has no characters.",
        )

    active = get_active_character(profile)
    if active is None:
        return ActionResult(
            ok=False,
            code="NO_ACTIVE_CHARACTER",
            message="Cannot complete a quest without an active character.",
        )

    if not isinstance(caller_source, str) or caller_source not in balance.ALLOWED_CALLER_SOURCES:
        return ActionResult(
            ok=False,
            code="INVALID_CALLER_SOURCE",
            message=(
                f"Invalid caller_source {caller_source!r}. "
                f"Allowed: {', '.join(balance.ALLOWED_CALLER_SOURCES)}."
            ),
        )

    # Hard anti-LLM-submission rule: LLM must NEVER complete quests or submit evidence.
    if caller_source == "llm":
        return ActionResult(
            ok=False,
            code="LLM_COMPLETION_FORBIDDEN",
            message=(
                "The LLM cannot submit quest evidence, attest, or complete quests on "
                "the player's behalf."
            ),
        )

    if not isinstance(quest_id, str) or not quest_id.strip():
        return ActionResult(
            ok=False,
            code="UNKNOWN_QUEST_ID",
            message="quest_id must be a non-empty string.",
        )

    quest = get_quest(quest_id)
    if quest is None:
        return ActionResult(
            ok=False,
            code="UNKNOWN_QUEST_ID",
            message=f"Unknown quest ID {quest_id!r}.",
        )

    if (
        not isinstance(verification_mode, str)
        or verification_mode not in balance.ALLOWED_VERIFICATION_MODES
        or verification_mode not in quest.verification_modes
    ):
        return ActionResult(
            ok=False,
            code="UNSUPPORTED_VERIFICATION_MODE",
            message=(
                f"Verification mode {verification_mode!r} is not supported for {quest.id!r}. "
                f"Supported: {', '.join(quest.verification_modes)}."
            ),
        )

    # Caller-source <-> verification-mode enforcement.
    if verification_mode in ("structured_evidence", "player_attestation"):
        if caller_source != "player":
            return ActionResult(
                ok=False,
                code="CALLER_NOT_ALLOWED",
                message=f"{verification_mode} requires caller_source='player'.",
            )
    elif verification_mode == "automated_probe":
        if caller_source != "system":
            return ActionResult(
                ok=False,
                code="CALLER_NOT_ALLOWED",
                message="automated_probe requires caller_source='system'.",
            )

    missing = _missing_prerequisites(profile, quest)
    if missing:
        return ActionResult(
            ok=False,
            code="PREREQUISITE_NOT_MET",
            message=f"Quest {quest.id!r} requires completing: {', '.join(missing)}.",
            data={"missing_prerequisites": missing},
        )

    try:
        now = _now_utc(clock)
    except ValueError as exc:
        return ActionResult(ok=False, code="INVALID_CLOCK", message=str(exc))

    iso_now = _format_utc_iso(now)
    normalized_target: str | None = None

    if not quest.repeatable:
        if quest.id in profile.completed_quests:
            return ActionResult(
                ok=False,
                code="ALREADY_COMPLETED",
                message=f"Quest {quest.id!r} has already been completed.",
            )
    else:
        if quest.target_key_required:
            if target_key is None:
                return ActionResult(
                    ok=False,
                    code="MISSING_TARGET_KEY",
                    message=f"Repeatable bounty {quest.id!r} requires a unique target_key.",
                )
            try:
                normalized_target = normalize_target_key(target_key)
            except ModelValidationError as exc:
                return ActionResult(ok=False, code=exc.code, message=str(exc))

            if any(
                rec.quest_id == quest.id and rec.target_key == normalized_target
                for rec in profile.bounty_completions
            ):
                return ActionResult(
                    ok=False,
                    code="DUPLICATE_BOUNTY_TARGET",
                    message=(
                        f"Bounty {quest.id!r} has already been claimed for target "
                        f"{normalized_target!r}."
                    ),
                    data={"quest_id": quest.id, "target_key": normalized_target},
                )

        today_utc = now.date()
        claimed_today = count_bounties_on_utc_date(profile, today_utc)
        if claimed_today >= balance.MAX_DAILY_BOUNTIES:
            return ActionResult(
                ok=False,
                code="DAILY_BOUNTY_CAP",
                message=(
                    f"Daily bounty cap reached ({claimed_today}/{balance.MAX_DAILY_BOUNTIES} "
                    f"for UTC date {today_utc.isoformat()})."
                ),
                data={
                    "claimed_today": claimed_today,
                    "max_daily_bounties": balance.MAX_DAILY_BOUNTIES,
                    "utc_date": today_utc.isoformat(),
                },
            )

    # Deterministic evidence / attestation / probe verification.
    verdict = verify_quest_submission(
        quest,
        verification_mode=verification_mode,
        evidence=evidence,
        probe_result=probe_result,
    )
    if not verdict.ok:
        return ActionResult(
            ok=False,
            code=verdict.code,
            message=verdict.message,
            data={"quest_id": quest.id, "verification_mode": verification_mode},
        )

    # Look up base reward strictly from balance.QUEST_TIER_XP and apply via private helper.
    base_xp = balance.QUEST_TIER_XP[quest.tier]
    reward_res = _award_quest_reward(profile, base_xp, updated_at=iso_now)
    if not reward_res.ok:
        return reward_res

    bonus_xp = int(reward_res.data["bonus_xp"])
    effective_xp = int(reward_res.data["effective_xp"])
    gold_awarded = int(reward_res.data["gold_awarded"])

    # Record completion audit trail and clear from active_quests if present.
    profile.active_quests = [
        active_q for active_q in profile.active_quests if active_q.quest_id != quest.id
    ]
    if not quest.repeatable:
        profile.completed_quests[quest.id] = CompletedQuestRecord(
            completed_at=iso_now,
            character_id=active.id,
            verification_mode=verification_mode,
            base_xp=base_xp,
            bonus_xp=bonus_xp,
            effective_xp=effective_xp,
            gold_awarded=gold_awarded,
        )
        completion_event = EngineEvent(
            event_type="QUEST_COMPLETED",
            message=(
                f"{active.name} completed '{quest.title}' "
                f"(+{effective_xp} XP [{base_xp} base + {bonus_xp} gear], +{gold_awarded} gold)."
                if bonus_xp > 0
                else f"{active.name} completed '{quest.title}' (+{effective_xp} XP, +{gold_awarded} gold)."
            ),
            data={
                "quest_id": quest.id,
                "title": quest.title,
                "track": quest.track,
                "tier": quest.tier,
                "character_id": active.id,
                "verification_mode": verification_mode,
                "base_xp": base_xp,
                "bonus_xp": bonus_xp,
                "effective_xp": effective_xp,
                "xp_awarded": effective_xp,
                "gold_awarded": gold_awarded,
                "completed_at": iso_now,
            },
        )
        result_code = "QUEST_COMPLETED"
    else:
        assert normalized_target is not None
        profile.bounty_completions.append(
            BountyRecord(
                quest_id=quest.id,
                target_key=normalized_target,
                completed_at=iso_now,
                character_id=active.id,
                base_xp=base_xp,
                bonus_xp=bonus_xp,
                effective_xp=effective_xp,
                gold_awarded=gold_awarded,
            )
        )
        completion_event = EngineEvent(
            event_type="BOUNTY_COMPLETED",
            message=(
                f"{active.name} completed '{quest.title}' for target '{normalized_target}' "
                f"(+{effective_xp} XP [{base_xp} base + {bonus_xp} gear], +{gold_awarded} gold)."
                if bonus_xp > 0
                else f"{active.name} completed '{quest.title}' for target '{normalized_target}' "
                f"(+{effective_xp} XP, +{gold_awarded} gold)."
            ),
            data={
                "quest_id": quest.id,
                "title": quest.title,
                "target_key": normalized_target,
                "character_id": active.id,
                "verification_mode": verification_mode,
                "base_xp": base_xp,
                "bonus_xp": bonus_xp,
                "effective_xp": effective_xp,
                "xp_awarded": effective_xp,
                "gold_awarded": gold_awarded,
                "completed_at": iso_now,
            },
        )
        result_code = "BOUNTY_COMPLETED"

    combined_data = dict(reward_res.data)
    combined_data.update(
        {
            "quest_id": quest.id,
            "quest_title": quest.title,
            "verification_mode": verification_mode,
            "completed_at": iso_now,
        }
    )
    if normalized_target is not None:
        combined_data["target_key"] = normalized_target

    return ActionResult(
        ok=True,
        code=result_code,
        message=completion_event.message,
        events=(completion_event, *reward_res.events),
        data=combined_data,
    )


__all__ = [
    "Clock",
    "accept_quest",
    "complete_quest",
    "count_bounties_on_utc_date",
    "get_available_quests",
    "normalize_target_key",
]
