"""Thin Hermes host integration adapter (Milestone 9 Phase A — Provisional Contract).

Contains only the host-agnostic `HostAdapter` protocol, generated LLM tool
surface, and thin `LocalLegendsSession` glue. Real Hermes manifest, entry-point,
and host wiring belong to Milestone 9 Phase B once `HERMES_API_QUESTIONS.md`
(`H-02`–`H-10`) is answered against the real Hermes installation.
"""

from local_legends.hermes_adapter import contract, session, tools

__all__ = ["contract", "session", "tools"]
