"""Hermes 1.0.2 directory-plugin entry point for Local Legends.

Delegates strictly to `local_legends.hermes_adapter.plugin.register(ctx)`.
Zero game logic lives in this wrapper.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent / "src"


def _ensure_src_on_path() -> None:
    src_str = str(_SRC_DIR)
    if _SRC_DIR.is_dir() and src_str not in sys.path:
        sys.path.insert(0, src_str)


def register(ctx: Any) -> Any:
    """Hermes plugin entry point called once at plugin load."""
    _ensure_src_on_path()
    from local_legends.hermes_adapter.plugin import register as _register

    return _register(ctx)


__all__ = ["register"]
