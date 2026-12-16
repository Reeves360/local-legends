"""Thin Hermes host integration adapter (Milestone 9 Phase A & Phase B).

Contains the host-agnostic `HostAdapter` protocol, generated 9-tool non-authority
LLM tool surface, thin `LocalLegendsSession` glue, and real Hermes 1.0.2 plugin
wiring (`plugin.register(ctx)`) built strictly from `HERMES_API_ANSWERS.md`.
"""

from local_legends.hermes_adapter import contract, plugin, session, tools

__all__ = ["contract", "plugin", "session", "tools"]
