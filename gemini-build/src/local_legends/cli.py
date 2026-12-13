"""Standalone local text CLI for Local Legends (`python -m local_legends`).

Delegates 100% of gameplay, command parsing, persistence, and rendering to
`hermes_adapter.session`, `engine.commands`, and `sage.renderer` — zero game
rules or balance logic live here.
"""

from __future__ import annotations

import argparse
import errno
import os
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final, TextIO

from local_legends import __version__
from local_legends.engine import balance
from local_legends.hermes_adapter.contract import (
    CommandHandler,
    EventOrigin,
    ToolSpec,
)
from local_legends.hermes_adapter.session import Clock, LocalLegendsSession
from local_legends.sage.renderer import render_help, render_status

_EXIT_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "exit",
        "quit",
        "/exit",
        "/quit",
        f"{balance.COMMAND_NAMESPACE} exit",
        f"{balance.COMMAND_NAMESPACE} quit",
    }
)


class _CliDirectPlayerEvent:
    """Private sentinel marking input read directly from the local player stdin."""


class StdioHost:
    """Minimal HostAdapter implementation for local interactive terminal sessions."""

    def __init__(
        self,
        *,
        persistent_data_dir: Path | None = None,
        out: TextIO | None = None,
    ) -> None:
        self._persistent_data_dir = persistent_data_dir
        self._out: TextIO = out if out is not None else sys.stdout
        self.command_handlers: dict[str, CommandHandler] = {}
        self.registered_tools: tuple[ToolSpec, ...] = ()
        self.latest_system_prompt: str = ""

    def register_command_handler(self, namespace: str, handler: CommandHandler) -> None:
        self.command_handlers[namespace] = handler

    def register_tools(self, tools: tuple[ToolSpec, ...]) -> None:
        self.registered_tools = tuple(tools)

    def set_system_prompt_context(self, context: str) -> None:
        self.latest_system_prompt = context

    def get_persistent_data_dir(self) -> Path | None:
        return self._persistent_data_dir

    def get_event_origin(self, raw_event: Any) -> EventOrigin:
        if isinstance(raw_event, _CliDirectPlayerEvent):
            return EventOrigin.DIRECT_PLAYER
        return EventOrigin.UNKNOWN

    def emit_text(self, text: str) -> None:
        print(text, file=self._out, flush=True)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m local_legends",
        description=(
            "Local Legends — Guided RPG MUD for Local LLMs. "
            "The computer is your dungeon."
        ),
    )
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=None,
        help=(
            "Optional save directory override (defaults to LOCAL_LEGENDS_SAVE_DIR "
            "or OS user-data directory; never writes inside the package tree)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"local-legends {__version__}",
    )
    return parser


def _is_broken_pipe(exc: OSError, out_stream: TextIO) -> bool:
    if isinstance(exc, BrokenPipeError):
        return True
    if exc.errno == errno.EPIPE or getattr(exc, "winerror", None) == 232:
        return True
    # Windows CRT raises EINVAL (Errno 22) when writing/flushing to a closed stdout pipe.
    if os.name == "nt" and exc.errno == errno.EINVAL and out_stream is sys.stdout:
        return True
    return False


def _silence_broken_stdout(out_stream: TextIO) -> None:
    """Prevent Python shutdown from printing pipe errors when real stdout closes early."""
    if out_stream is not sys.stdout:
        return
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
    except OSError:
        pass
    try:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    except OSError:
        pass


def _write_line(out: TextIO, text: str = "") -> None:
    print(text, file=out, flush=True)


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    clock: Clock | None = None,
    rng: random.Random | None = None,
) -> int:
    """Run the interactive standalone text CLI and return a process exit code."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    in_stream: TextIO = stdin if stdin is not None else sys.stdin
    out_stream: TextIO = stdout if stdout is not None else sys.stdout

    host = StdioHost(persistent_data_dir=args.save_dir, out=out_stream)
    session = LocalLegendsSession(host, clock=clock, rng=rng)

    try:
        startup = session.start()

        _write_line(out_stream, f"Local Legends v{__version__} — Guided RPG MUD for Local LLMs")
        _write_line(out_stream, "The computer is your dungeon. Type '/legends help' or 'exit'.")
        _write_line(out_stream)

        if startup.code == "ONBOARDING_STARTED":
            _write_line(out_stream, startup.message)
            _write_line(out_stream)
            _write_line(out_stream, render_help())
        elif startup.ok:
            _write_line(out_stream, render_status(session.profile, clock=clock))
        else:
            _write_line(
                out_stream,
                "Your existing save was left untouched. Run '/legends recover' to restore backup or 'exit'.",
            )

        handler = host.command_handlers[balance.COMMAND_NAMESPACE]
        is_tty = bool(getattr(in_stream, "isatty", lambda: False)())

        while True:
            try:
                if is_tty:
                    out_stream.write("\n> ")
                    out_stream.flush()
                raw_line = in_stream.readline()
            except KeyboardInterrupt:
                _write_line(out_stream, "\nInterrupted. Farewell, adventurer — your save is safe.")
                return 0

            if raw_line == "":
                _write_line(out_stream, "\nFarewell, adventurer — your save is safe.")
                return 0

            line = raw_line.strip()
            if not line:
                continue

            if line.casefold() in _EXIT_TOKENS:
                _write_line(out_stream, "Farewell, adventurer — your save is safe.")
                return 0

            if not line.startswith(balance.COMMAND_NAMESPACE):
                _write_line(
                    out_stream,
                    f"Commands must start with '{balance.COMMAND_NAMESPACE}' "
                    f"(try '{balance.COMMAND_NAMESPACE} help'), or type 'exit' to quit.",
                )
                continue

            handler(line, raw_event=_CliDirectPlayerEvent())
    except OSError as exc:
        if _is_broken_pipe(exc, out_stream):
            _silence_broken_stdout(out_stream)
            return 0
        raise


def main(argv: Sequence[str] | None = None) -> int:
    return run_cli(argv)


__all__ = [
    "StdioHost",
    "build_arg_parser",
    "main",
    "run_cli",
]
