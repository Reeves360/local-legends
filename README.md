# Local Legends™

> **Guided RPG MUD for Local LLMs — learn local LLMs while you play. The computer is your dungeon.**

**Local Legends** is a text-first, solo, guided RPG/MUD that teaches you how to install, configure, benchmark, and master local Large Language Models on your own computer.

Create an adventurer, complete real local-LLM setup quests across 5 tracks (Forge/Harness, Models & Quantization, Voice STT/TTS, Plugins & Tools, Benchmarking & Tuning), earn XP, gold, levels, and Quartermaster gear, and unlock a full party of up to 5 adventurers at Profile Levels 25, 50, 75, and 100.

The deterministic game engine owns all state — XP, gold, levels, inventory, quest completion, and saves. The LLM (Sage, your Dungeon Master) narrates, teaches, and suggests, but can never award XP, spend gold, or complete a quest on the player's behalf.

## Two builds, one spec

This repository contains two independent implementations of the same design, built in parallel by two different AI builders. They share no code.

| | [`gemini-build/`](gemini-build/) | `hermes-build/` |
|---|---|---|
| Builder | Google Gemini (Antigravity) | Hermes Agent with a local Qwen model |
| Status | Milestones 0–10 + Hermes wiring complete; **live in Hermes**, smoke test a–h PASS (Dec 15, 2026), footer fix + HP decay; 275 tests passing | In progress (not yet in this repo) |
| Live playtest | Verified with local `qwen3:8b` and `gemma4:e4b` via Ollama | Pending |
| Playable today | Yes — Hermes plugin (`/legends`) or standalone text CLI | Not yet |

The Gemini build is the current reference implementation. The Hermes build will be added here once it reaches a verified milestone; whichever build proves stronger will become the mainline release.

## Quick start (Gemini build)

Requires Python 3.11+. From `gemini-build/`:

```powershell
$env:PYTHONPATH = "src"
python -m local_legends
```

See [`gemini-build/README.md`](gemini-build/README.md) for full instructions, project status, and playtest results.

## License

Copyright © 2026 Steven Reeves.

Local Legends is open-source software: you can use, copy, modify, and distribute it under the terms of the MIT License. See [`LICENSE`](LICENSE) for the full text.

"Local Legends" is a trademark of Steven Reeves. The MIT license covers the code; it does not grant rights to use the name for derivative products.
