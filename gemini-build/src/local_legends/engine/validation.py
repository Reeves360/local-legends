"""Zero-trust payload and boundary validation for the Local Legends dispatcher.

Every action accepted by `engine.dispatcher.dispatch` is validated here BEFORE
any game logic runs:
- Allowlisted actions only (with concise self-correcting hints for modest local models).
- Recursive forbidden-key scan across the entire payload tree (including nested
  dicts and lists) rejecting `xp`, `gold`, `level`, `lifetime_xp`, `unlocked_slots`,
  `completed_quests`, `bypass_verification`, `force`, `price`, `caller_source`, etc.
- Exact per-action key allowlists (zero extra keys anywhere).
- Strict type checking (booleans rejected as ints/floats), control-character
  rejection, length caps, and closed enum checks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from local_legends.engine import balance

# Forbidden keys that must NEVER appear at any depth in a dispatch payload.
FORBIDDEN_PAYLOAD_KEYS: Final[frozenset[str]] = balance.FORBIDDEN_LLM_FIELDS | frozenset(
    {
        "price",
        "caller_source",
        "effect",
        "xp_bonus_pct",
        "base_xp",
        "bonus_xp",
        "effective_xp",
        "xp_awarded",
        "gold_awarded",
    }
)

# Exact per-action allowed keys (required keys, optional keys).
ACTION_SCHEMAS: Final[Mapping[str, tuple[frozenset[str], frozenset[str]]]] = {
    "help": (frozenset(), frozenset()),
    "status": (frozenset(), frozenset()),
    "sheet": (frozenset(), frozenset({"character_id"})),
    "party": (frozenset(), frozenset()),
    "list_quests": (frozenset(), frozenset({"track"})),
    "list_shop": (frozenset(), frozenset({"slot"})),
    "create_character": (
        frozenset(),
        frozenset({"name", "class", "gender", "ancestry", "appearance", "randomize"}),
    ),
    "switch_character": (frozenset({"character_id"}), frozenset()),
    "accept_quest": (frozenset({"quest_id"}), frozenset()),
    "complete_quest": (
        frozenset({"quest_id", "verification_mode"}),
        frozenset({"evidence", "probe_result", "target_key"}),
    ),
    "buy_item": (frozenset({"item_id"}), frozenset()),
    "equip_item": (frozenset({"item_id"}), frozenset({"character_id"})),
    "unequip_slot": (frozenset({"slot"}), frozenset({"character_id"})),
    "use_potion": (frozenset(), frozenset({"item_id", "character_id"})),
    "record_activity": (frozenset({"timestamp"}), frozenset()),
    "save_profile": (frozenset(), frozenset({"save_dir"})),
    "load_profile": (frozenset(), frozenset({"save_dir"})),
    "recover_backup": (frozenset(), frozenset({"save_dir"})),
}

ALLOWED_ACTIONS: Final[tuple[str, ...]] = tuple(ACTION_SCHEMAS.keys())

_DIRECTIVE_STRINGS: Final[frozenset[str]] = frozenset({"skip", "randomize"})
_MAX_SAVE_DIR_LENGTH: Final[int] = 512


@dataclass(frozen=True, slots=True)
class ValidationFailure:
    """Structured boundary validation failure with concise modest-model hint."""

    code: str
    message: str
    hint: str | None = None


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def _scan_forbidden_keys(obj: Any, *, path: str = "payload") -> ValidationFailure | None:
    """Recursively reject forbidden keys at any depth (dicts or lists of dicts)."""
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            if not isinstance(key, str):
                return ValidationFailure(
                    code="INVALID_PAYLOAD_TYPE",
                    message=f"Object keys in {path} must be strings.",
                    hint="Use plain JSON objects with string keys only.",
                )
            if key in FORBIDDEN_PAYLOAD_KEYS:
                return ValidationFailure(
                    code="FORBIDDEN_PARAMETER",
                    message=f"Forbidden parameter '{key}' at {path}.{key} is not allowed.",
                    hint="Game state values (xp, gold, level, price, caller_source) are owned by the engine.",
                )
            nested_err = _scan_forbidden_keys(value, path=f"{path}.{key}")
            if nested_err is not None:
                return nested_err
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            nested_err = _scan_forbidden_keys(item, path=f"{path}[{idx}]")
            if nested_err is not None:
                return nested_err
    return None


def _expected_keys_hint(action: str) -> str:
    required, optional = ACTION_SCHEMAS[action]
    if not required and not optional:
        return f"Expected empty payload {{}} for '{action}'."
    parts: list[str] = []
    if required:
        parts.append("required: " + ", ".join(sorted(required)))
    if optional:
        parts.append("optional: " + ", ".join(sorted(optional)))
    return f"Expected keys for '{action}' ({'; '.join(parts)})."


def _check_string(
    value: Any,
    *,
    field: str,
    min_len: int = 1,
    max_len: int = balance.MAX_ID_LENGTH,
    allow_none: bool = False,
) -> ValidationFailure | None:
    if value is None:
        if allow_none:
            return None
        return ValidationFailure(
            code="INVALID_PAYLOAD_TYPE",
            message=f"Field '{field}' must be a string (got null).",
        )
    if not isinstance(value, str):
        return ValidationFailure(
            code="INVALID_PAYLOAD_TYPE",
            message=f"Field '{field}' must be a string.",
        )
    if _has_control_chars(value):
        return ValidationFailure(
            code="INVALID_CHARACTERS",
            message=f"Field '{field}' must not contain control characters.",
        )
    cleaned = value.strip()
    if len(cleaned) < min_len:
        return ValidationFailure(
            code="INVALID_VALUE",
            message=f"Field '{field}' must be at least {min_len} character(s).",
        )
    if len(cleaned) > max_len:
        return ValidationFailure(
            code="TOO_LONG",
            message=f"Field '{field}' exceeds max length of {max_len} character(s).",
        )
    return None


def parse_json_payload(raw_json: str) -> tuple[dict[str, Any] | None, ValidationFailure | None]:
    """Safely parse a raw JSON tool payload string (modest-model resilient)."""
    if not isinstance(raw_json, str):
        return None, ValidationFailure(
            code="INVALID_PAYLOAD_TYPE",
            message="JSON payload must be a string.",
            hint="Pass a valid JSON object string, e.g. '{}'.",
        )
    if len(raw_json) > balance.MAX_COMMAND_LENGTH * 2:
        return None, ValidationFailure(
            code="TOO_LONG",
            message="JSON payload exceeds maximum allowed size.",
        )
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return None, ValidationFailure(
            code="MALFORMED_JSON",
            message=f"Malformed JSON payload: {exc.msg}.",
            hint="Return a valid JSON object with double-quoted keys.",
        )
    if not isinstance(parsed, dict):
        return None, ValidationFailure(
            code="INVALID_PAYLOAD_TYPE",
            message="JSON payload root must be an object.",
            hint="Wrap arguments in a JSON object {...}.",
        )
    return parsed, None


def validate_action_payload(
    action: str, payload: Any
) -> tuple[dict[str, Any] | None, ValidationFailure | None]:
    """Validate `action` and `payload` strictly against `ACTION_SCHEMAS`.

    Returns `(validated_copy, None)` on success or `(None, ValidationFailure)` on error.
    """
    if not isinstance(action, str) or action not in ACTION_SCHEMAS:
        return None, ValidationFailure(
            code="UNKNOWN_ACTION",
            message=f"Unknown action {action!r}.",
            hint="Valid actions: " + ", ".join(ALLOWED_ACTIONS) + ".",
        )

    if not isinstance(payload, Mapping):
        return None, ValidationFailure(
            code="INVALID_PAYLOAD_TYPE",
            message=f"Payload for '{action}' must be an object/mapping.",
            hint=_expected_keys_hint(action),
        )

    # 1. Recursive forbidden-key check across entire payload tree (top-level & nested).
    forbidden_err = _scan_forbidden_keys(payload, path="payload")
    if forbidden_err is not None:
        return None, forbidden_err

    # 2. Exact top-level key allowlist & required-key check.
    required_keys, optional_keys = ACTION_SCHEMAS[action]
    allowed_keys = required_keys | optional_keys
    extra = sorted(set(payload.keys()) - allowed_keys)
    if extra:
        return None, ValidationFailure(
            code="EXTRA_FIELDS_NOT_ALLOWED",
            message=f"Unexpected key(s) in '{action}': {', '.join(extra)}.",
            hint=_expected_keys_hint(action),
        )

    missing = sorted(required_keys - set(payload.keys()))
    if missing:
        return None, ValidationFailure(
            code="MISSING_REQUIRED_FIELD",
            message=f"Missing required key(s) for '{action}': {', '.join(missing)}.",
            hint=_expected_keys_hint(action),
        )

    # 3. Per-action field types, length caps, and closed enum checks.
    err = _validate_action_fields(action, payload)
    if err is not None:
        return None, err

    return dict(payload), None


def _validate_action_fields(action: str, payload: Mapping[str, Any]) -> ValidationFailure | None:
    if action in ("help", "status", "party"):
        return None

    if action == "sheet":
        if "character_id" in payload:
            return _check_string(payload["character_id"], field="character_id", allow_none=True)
        return None

    if action == "list_quests":
        if "track" in payload and payload["track"] is not None:
            err = _check_string(payload["track"], field="track", max_len=32)
            if err is not None:
                return err
            if payload["track"] not in balance.ALLOWED_QUEST_TRACKS:
                return ValidationFailure(
                    code="INVALID_TRACK",
                    message=f"Invalid track {payload['track']!r}.",
                    hint="Valid tracks: " + ", ".join(balance.ALLOWED_QUEST_TRACKS) + ".",
                )
        return None

    if action == "list_shop":
        if "slot" in payload and payload["slot"] is not None:
            err = _check_string(payload["slot"], field="slot", max_len=32)
            if err is not None:
                return err
            if payload["slot"] not in balance.SHOP_SLOTS:
                return ValidationFailure(
                    code="INVALID_SLOT",
                    message=f"Invalid slot {payload['slot']!r}.",
                    hint="Valid slots: " + ", ".join(balance.SHOP_SLOTS) + ".",
                )
        return None

    if action == "create_character":
        return _validate_create_character_payload(payload)

    if action == "switch_character":
        return _check_string(payload["character_id"], field="character_id")

    if action == "accept_quest":
        return _check_string(payload["quest_id"], field="quest_id")

    if action == "complete_quest":
        err = _check_string(payload["quest_id"], field="quest_id")
        if err is not None:
            return err
        err = _check_string(payload["verification_mode"], field="verification_mode", max_len=40)
        if err is not None:
            return err
        if payload["verification_mode"] not in balance.ALLOWED_VERIFICATION_MODES:
            return ValidationFailure(
                code="UNSUPPORTED_VERIFICATION_MODE",
                message=f"Invalid verification_mode {payload['verification_mode']!r}.",
                hint="Valid modes: " + ", ".join(balance.ALLOWED_VERIFICATION_MODES) + ".",
            )
        if "evidence" in payload and payload["evidence"] is not None:
            if not isinstance(payload["evidence"], Mapping):
                return ValidationFailure(
                    code="INVALID_PAYLOAD_TYPE",
                    message="Field 'evidence' must be a JSON object/mapping.",
                )
        if "probe_result" in payload and payload["probe_result"] is not None:
            if not isinstance(payload["probe_result"], Mapping):
                return ValidationFailure(
                    code="INVALID_PAYLOAD_TYPE",
                    message="Field 'probe_result' must be a JSON object/mapping.",
                )
        if "target_key" in payload and payload["target_key"] is not None:
            err = _check_string(payload["target_key"], field="target_key")
            if err is not None:
                return err
        return None

    if action == "buy_item":
        return _check_string(payload["item_id"], field="item_id")

    if action == "equip_item":
        err = _check_string(payload["item_id"], field="item_id")
        if err is not None:
            return err
        if "character_id" in payload:
            return _check_string(payload["character_id"], field="character_id", allow_none=True)
        return None

    if action == "unequip_slot":
        err = _check_string(payload["slot"], field="slot", max_len=32)
        if err is not None:
            return err
        if payload["slot"] not in balance.EQUIPMENT_SLOTS:
            return ValidationFailure(
                code="INVALID_SLOT",
                message=f"Invalid slot {payload['slot']!r}.",
                hint="Valid slots: " + ", ".join(balance.EQUIPMENT_SLOTS) + ".",
            )
        if "character_id" in payload:
            return _check_string(payload["character_id"], field="character_id", allow_none=True)
        return None

    if action == "use_potion":
        if "item_id" in payload and payload["item_id"] is not None:
            err = _check_string(payload["item_id"], field="item_id")
            if err is not None:
                return err
        if "character_id" in payload:
            return _check_string(payload["character_id"], field="character_id", allow_none=True)
        return None

    if action == "record_activity":
        return _check_string(payload["timestamp"], field="timestamp", min_len=10, max_len=64)

    if action in ("save_profile", "load_profile", "recover_backup"):
        if "save_dir" in payload:
            return _check_string(
                payload["save_dir"],
                field="save_dir",
                min_len=1,
                max_len=_MAX_SAVE_DIR_LENGTH,
                allow_none=True,
            )
        return None

    return None


def _validate_create_character_payload(payload: Mapping[str, Any]) -> ValidationFailure | None:
    if "randomize" in payload:
        if not isinstance(payload["randomize"], bool):
            return ValidationFailure(
                code="INVALID_PAYLOAD_TYPE",
                message="Field 'randomize' must be a boolean.",
            )

    if "name" in payload and payload["name"] is not None:
        err = _check_string(
            payload["name"],
            field="name",
            min_len=balance.MIN_NAME_LENGTH,
            max_len=balance.MAX_NAME_LENGTH,
        )
        if err is not None:
            return err

    if "class" in payload and payload["class"] is not None:
        err = _check_string(payload["class"], field="class", max_len=32)
        if err is not None:
            return err
        cls_norm = payload["class"].strip().casefold()
        if cls_norm not in _DIRECTIVE_STRINGS and cls_norm not in balance.ALLOWED_CLASSES:
            return ValidationFailure(
                code="INVALID_CLASS",
                message=f"Invalid class {payload['class']!r}.",
                hint="Valid classes: " + ", ".join(balance.ALLOWED_CLASSES) + " (or skip/randomize).",
            )

    if "ancestry" in payload and payload["ancestry"] is not None:
        err = _check_string(payload["ancestry"], field="ancestry", max_len=32)
        if err is not None:
            return err
        anc_norm = payload["ancestry"].strip().casefold()
        if anc_norm not in _DIRECTIVE_STRINGS and anc_norm not in balance.ALLOWED_ANCESTRIES:
            return ValidationFailure(
                code="INVALID_ANCESTRY",
                message=f"Invalid ancestry {payload['ancestry']!r}.",
                hint="Valid ancestries: " + ", ".join(balance.ALLOWED_ANCESTRIES) + " (or skip/randomize).",
            )

    if "gender" in payload and payload["gender"] is not None:
        err = _check_string(
            payload["gender"],
            field="gender",
            min_len=0,
            max_len=balance.MAX_GENDER_LENGTH,
        )
        if err is not None:
            return err

    if "appearance" in payload and payload["appearance"] is not None:
        app = payload["appearance"]
        if isinstance(app, str):
            if app.strip().casefold() not in _DIRECTIVE_STRINGS:
                return ValidationFailure(
                    code="INVALID_VALUE",
                    message="String 'appearance' directive must be 'skip' or 'randomize'.",
                )
        elif isinstance(app, Mapping):
            allowed_app = frozenset(balance.APPEARANCE_FIELDS)
            extra_app = sorted(set(app.keys()) - allowed_app)
            if extra_app:
                return ValidationFailure(
                    code="EXTRA_FIELDS_NOT_ALLOWED",
                    message=f"Unexpected appearance key(s): {', '.join(extra_app)}.",
                    hint="Valid appearance fields: " + ", ".join(balance.APPEARANCE_FIELDS) + ".",
                )
            for attr, val in app.items():
                if val is None:
                    continue
                err = _check_string(
                    val,
                    field=f"appearance.{attr}",
                    min_len=0,
                    max_len=balance.APPEARANCE_MAX_LENGTHS[attr],
                )
                if err is not None:
                    return err
        else:
            return ValidationFailure(
                code="INVALID_PAYLOAD_TYPE",
                message="Field 'appearance' must be a mapping, 'skip', 'randomize', or null.",
            )

    return None


__all__ = [
    "ACTION_SCHEMAS",
    "ALLOWED_ACTIONS",
    "FORBIDDEN_PAYLOAD_KEYS",
    "ValidationFailure",
    "parse_json_payload",
    "validate_action_payload",
]
