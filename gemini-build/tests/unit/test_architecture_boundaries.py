"""Architectural boundary tests for Milestone 0.

Guarantees that the core engine stays strictly modular and independent of
Hermes (and never exports internal XP-awarding helpers).
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "local_legends"
ENGINE_DIR = SRC_ROOT / "engine"
STORAGE_DIR = SRC_ROOT / "storage"
SAGE_DIR = SRC_ROOT / "sage"
HERMES_ADAPTER_DIR = SRC_ROOT / "hermes_adapter"


def _iter_python_files(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.py"))


def _extract_imported_targets(py_file: Path) -> list[str]:
    """Return normalized module/symbol targets referenced by import statements."""
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    targets: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            module = node.module or ""
            base = f"{prefix}{module}"
            if base:
                targets.append(base)
            for alias in node.names:
                targets.append(f"{base}.{alias.name}" if base else alias.name)
    return targets


def _references_segment(target: str, forbidden_segment: str) -> bool:
    segments = [seg for seg in target.split(".") if seg]
    return forbidden_segment in segments


def test_required_package_layout_exists() -> None:
    for directory in (ENGINE_DIR, STORAGE_DIR, SAGE_DIR, HERMES_ADAPTER_DIR):
        assert directory.is_dir(), f"Missing expected package directory: {directory}"
        assert (directory / "__init__.py").is_file(), (
            f"Missing __init__.py in package: {directory}"
        )


def test_engine_never_imports_hermes_adapter_or_hermes() -> None:
    engine_files = _iter_python_files(ENGINE_DIR)
    assert engine_files, "Expected at least one module in engine/"

    violations: list[str] = []
    for py_file in engine_files:
        for target in _extract_imported_targets(py_file):
            if _references_segment(target, "hermes_adapter") or _references_segment(
                target, "hermes"
            ):
                violations.append(f"{py_file.name}: imports '{target}'")

    assert not violations, (
        "engine/ must never import hermes_adapter or Hermes modules: "
        + "; ".join(violations)
    )


def test_engine_does_not_import_outer_layers() -> None:
    """Enforce Milestone 7 boundary:
    - engine/ never imports sage/ or hermes_adapter/.
    - Only engine/dispatcher.py may import storage, and ONLY via save_store's
      public save_profile / load_profile / recover_from_backup interface.
    """
    allowed_dispatcher_storage_symbols = {
        "save_profile",
        "load_profile",
        "recover_from_backup",
    }
    violations: list[str] = []
    for py_file in _iter_python_files(ENGINE_DIR):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    segs = alias.name.split(".")
                    if "sage" in segs or "hermes_adapter" in segs or "hermes" in segs:
                        violations.append(f"{py_file.name}: imports '{alias.name}'")
                    if "storage" in segs:
                        violations.append(f"{py_file.name}: raw import '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                segs = [s for s in module.split(".") if s]
                if "sage" in segs or "hermes_adapter" in segs or "hermes" in segs:
                    violations.append(f"{py_file.name}: from '{module}'")
                if "storage" in segs:
                    if py_file.name != "dispatcher.py" or module != "local_legends.storage.save_store":
                        violations.append(f"{py_file.name}: forbidden storage import '{module}'")
                    else:
                        for alias in node.names:
                            if alias.name not in allowed_dispatcher_storage_symbols:
                                violations.append(
                                    f"dispatcher.py: forbidden storage symbol '{alias.name}'"
                                )

    assert not violations, "Engine import boundary violated: " + "; ".join(violations)


def test_storage_and_sage_never_import_hermes_adapter() -> None:
    violations: list[str] = []
    for layer_dir in (STORAGE_DIR, SAGE_DIR):
        for py_file in _iter_python_files(layer_dir):
            for target in _extract_imported_targets(py_file):
                if _references_segment(target, "hermes_adapter") or _references_segment(
                    target, "hermes"
                ):
                    violations.append(f"{layer_dir.name}/{py_file.name}: '{target}'")

    assert not violations, (
        "storage/ and sage/ must never import hermes_adapter: " + "; ".join(violations)
    )


def test_sage_is_read_only_and_never_imports_storage_or_private_award_helpers() -> None:
    violations: list[str] = []
    for py_file in _iter_python_files(SAGE_DIR):
        for target in _extract_imported_targets(py_file):
            segments = [seg for seg in target.split(".") if seg]
            if "storage" in segments:
                violations.append(f"sage/{py_file.name}: imports storage '{target}'")
            if "_award_quest_reward" in segments or (
                "progression" in segments and any(seg.startswith("_") for seg in segments)
            ):
                violations.append(f"sage/{py_file.name}: imports private helper '{target}'")

    assert not violations, (
        "sage/ must never import storage/ or private XP helpers: " + "; ".join(violations)
    )


def test_storage_imports_only_engine_balance_and_models() -> None:
    """Enforce Milestone 6 boundary: storage/ imports engine balance/models only."""
    allowed_engine_submodules = {"balance", "models"}
    violations: list[str] = []

    for py_file in _iter_python_files(STORAGE_DIR):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    segs = alias.name.split(".")
                    if "sage" in segs or "hermes_adapter" in segs:
                        violations.append(f"{py_file.name}: imports '{alias.name}'")
                    if len(segs) >= 3 and segs[:2] == ["local_legends", "engine"]:
                        if segs[2] not in allowed_engine_submodules:
                            violations.append(f"{py_file.name}: imports '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                segs = [s for s in module.split(".") if s]
                if "sage" in segs or "hermes_adapter" in segs:
                    violations.append(f"{py_file.name}: from '{module}'")
                if len(segs) >= 2 and segs[:2] == ["local_legends", "engine"]:
                    if len(segs) == 2:
                        for alias in node.names:
                            if alias.name not in allowed_engine_submodules:
                                violations.append(
                                    f"{py_file.name}: from local_legends.engine import {alias.name}"
                                )
                    elif segs[2] not in allowed_engine_submodules:
                        violations.append(f"{py_file.name}: from '{module}'")

    assert not violations, (
        "storage/ may only import engine.balance and engine.models: "
        + "; ".join(violations)
    )


def test_engine_public_exports_never_expose_xp_award_helpers() -> None:
    import inspect

    import local_legends.engine as engine_pkg
    from local_legends.engine import (
        balance,
        character,
        commands,
        dispatcher,
        health,
        items,
        models,
        party,
        progression,
        quests,
        quests_data,
        shop,
        validation,
        verifiers,
    )

    forbidden_substrings = ("award_xp", "award_quest_reward", "grant_xp", "set_xp")
    modules_to_check = (
        engine_pkg,
        balance,
        models,
        character,
        party,
        health,
        progression,
        quests_data,
        verifiers,
        quests,
        items,
        shop,
        validation,
        dispatcher,
        commands,
    )

    for mod in modules_to_check:
        exported = getattr(mod, "__all__", [])
        for name in exported:
            assert not name.startswith("_"), (
                f"Private symbol '{name}' must never be exported in {mod.__name__}.__all__"
            )
            lower = name.lower()
            assert not any(tok in lower for tok in forbidden_substrings), (
                f"Internal XP helper '{name}' must never be exported from {mod.__name__}.__all__"
            )

    # No public function in quests, verifiers, items, shop, validation, dispatcher, or commands
    # may accept price/gold/xp/level/effect.
    forbidden_params = ("xp", "xp_amount", "gold", "price", "level", "effect", "xp_bonus_pct")
    for mod in (health, quests, verifiers, items, shop, validation, dispatcher, commands):
        for name in mod.__all__:
            obj = getattr(mod, name)
            if callable(obj) and not isinstance(obj, type):
                params = set(inspect.signature(obj).parameters.keys())
                for forbidden_param in forbidden_params:
                    assert forbidden_param not in params, (
                        f"Public function {mod.__name__}.{name} must not accept '{forbidden_param}'"
                    )

    # Selling/refunds are not specified in SPEC.md and must not be invented.
    for name in shop.__all__:
        assert "sell" not in name.lower() and "refund" not in name.lower()

    assert "_award_quest_reward" not in progression.__all__
    assert not hasattr(engine_pkg, "_award_quest_reward")


def test_hermes_adapter_never_imports_private_progression_helpers() -> None:
    adapter_files = _iter_python_files(HERMES_ADAPTER_DIR)
    violations: list[str] = []

    for py_file in adapter_files:
        for target in _extract_imported_targets(py_file):
            segments = [seg for seg in target.split(".") if seg]
            if "_award_quest_reward" in segments or (
                "progression" in segments and any(seg.startswith("_") for seg in segments)
            ):
                violations.append(f"{py_file.name}: imports '{target}'")

    assert not violations, (
        "hermes_adapter/ must never import private XP-awarding helpers: "
        + "; ".join(violations)
    )


def test_hermes_adapter_stays_thin_and_delegates_only() -> None:
    """Enforce Milestone 9 Phase A thin-adapter boundary:
    - hermes_adapter/ delegates only to engine.{balance,commands,dispatcher,models,validation},
      sage.{prompt,renderer}, and hermes_adapter.*.
    - Must never import game-rule internals (character, party, progression, quests_data,
      verifiers, quests, items, shop), never import storage/ directly (goes through
      engine.dispatcher), never import private `_` symbols from local_legends, and
      never import an invented `hermes` module while H-02..H-10 are unverified.
    """
    allowed_engine_submodules = {"balance", "commands", "dispatcher", "models", "validation"}
    allowed_sage_submodules = {"prompt", "renderer"}
    forbidden_engine_submodules = {
        "character",
        "party",
        "progression",
        "quests_data",
        "verifiers",
        "quests",
        "items",
        "shop",
    }
    violations: list[str] = []

    adapter_files = _iter_python_files(HERMES_ADAPTER_DIR)
    assert adapter_files, "Expected modules in hermes_adapter/"

    for py_file in adapter_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    segs = [s for s in alias.name.split(".") if s]
                    if "hermes" in segs:
                        violations.append(f"{py_file.name}: invented hermes import '{alias.name}'")
                    if "storage" in segs:
                        violations.append(f"{py_file.name}: direct storage import '{alias.name}'")
                    if len(segs) >= 3 and segs[:2] == ["local_legends", "engine"]:
                        if segs[2] not in allowed_engine_submodules:
                            violations.append(f"{py_file.name}: engine internal '{alias.name}'")
                    if len(segs) >= 3 and segs[:2] == ["local_legends", "sage"]:
                        if segs[2] not in allowed_sage_submodules:
                            violations.append(f"{py_file.name}: sage internal '{alias.name}'")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                segs = [s for s in module.split(".") if s]
                if "hermes" in segs:
                    violations.append(f"{py_file.name}: invented hermes import '{module}'")
                if "storage" in segs:
                    violations.append(f"{py_file.name}: direct storage import '{module}'")
                if segs and segs[0] == "local_legends":
                    for alias in node.names:
                        if alias.name.startswith("_"):
                            violations.append(
                                f"{py_file.name}: private symbol '{module}.{alias.name}'"
                            )
                if len(segs) >= 2 and segs[:2] == ["local_legends", "engine"]:
                    if len(segs) == 2:
                        for alias in node.names:
                            if alias.name not in allowed_engine_submodules:
                                violations.append(
                                    f"{py_file.name}: from local_legends.engine import {alias.name}"
                                )
                    elif segs[2] in forbidden_engine_submodules or segs[2] not in allowed_engine_submodules:
                        violations.append(f"{py_file.name}: forbidden engine module '{module}'")
                if len(segs) >= 2 and segs[:2] == ["local_legends", "sage"]:
                    if len(segs) == 2:
                        for alias in node.names:
                            if alias.name not in allowed_sage_submodules:
                                violations.append(
                                    f"{py_file.name}: from local_legends.sage import {alias.name}"
                                )
                    elif segs[2] not in allowed_sage_submodules:
                        violations.append(f"{py_file.name}: forbidden sage module '{module}'")

    assert not violations, "hermes_adapter thin-delegation boundary violated: " + "; ".join(
        violations
    )


def test_cli_stays_thin_and_core_layers_never_import_cli() -> None:
    """Enforce Milestone 10 Phase A boundary:
    - cli.py and __main__.py delegate strictly to existing session/renderer/balance layers
      and never import game-rule internals, storage/, or invented hermes modules.
    - engine/, storage/, and sage/ never import cli or __main__.
    """
    forbidden_cli_engine = {
        "character",
        "party",
        "progression",
        "quests_data",
        "verifiers",
        "quests",
        "items",
        "shop",
    }
    violations: list[str] = []

    for cli_name in ("cli.py", "__main__.py"):
        cli_file = SRC_ROOT / cli_name
        assert cli_file.is_file(), f"Missing standalone CLI module: {cli_file}"
        for target in _extract_imported_targets(cli_file):
            segs = [s for s in target.split(".") if s]
            if "hermes" in segs:
                violations.append(f"{cli_name}: invented hermes import '{target}'")
            if "storage" in segs:
                violations.append(f"{cli_name}: direct storage import '{target}'")
            if len(segs) >= 3 and segs[:2] == ["local_legends", "engine"]:
                if segs[2] in forbidden_cli_engine:
                    violations.append(f"{cli_name}: game-rule engine import '{target}'")

    for layer_dir in (ENGINE_DIR, STORAGE_DIR, SAGE_DIR):
        for py_file in _iter_python_files(layer_dir):
            for target in _extract_imported_targets(py_file):
                if _references_segment(target, "cli") or _references_segment(target, "__main__"):
                    violations.append(f"{layer_dir.name}/{py_file.name}: imports '{target}'")

    assert not violations, "CLI architectural boundary violated: " + "; ".join(violations)


def test_playtest_harness_imports_public_surfaces_only_and_stdlib() -> None:
    """Enforce Milestone 10 Phase B boundary:
    - scripts/playtest_local_model.py imports only stdlib + public engine/adapter/sage
      surfaces (balance, hermes_adapter.{contract,session,tools}, sage.prompt).
    - Never imports game-rule internals, storage/, private `_` symbols, invented hermes
      modules, or third-party HTTP/LLM libraries.
    """
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "playtest_local_model.py"
    assert script_path.is_file(), f"Missing playtest harness script: {script_path}"

    allowed_local_legends_modules = {
        "local_legends.engine",
        "local_legends.engine.balance",
        "local_legends.hermes_adapter.contract",
        "local_legends.hermes_adapter.session",
        "local_legends.hermes_adapter.tools",
        "local_legends.sage.prompt",
    }
    forbidden_third_party = {"requests", "httpx", "openai", "aiohttp", "anthropic", "ollama"}

    tree = ast.parse(script_path.read_text(encoding="utf-8"), filename=str(script_path))
    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in forbidden_third_party or "hermes" == top:
                    violations.append(f"forbidden import '{alias.name}'")
                if top == "local_legends" and alias.name not in allowed_local_legends_modules:
                    violations.append(f"non-public local_legends import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            top = module.split(".")[0]
            if top in forbidden_third_party or top == "hermes":
                violations.append(f"forbidden from-import '{module}'")
            if top == "local_legends":
                if module not in allowed_local_legends_modules:
                    violations.append(f"non-public local_legends module '{module}'")
                for alias in node.names:
                    if alias.name.startswith("_"):
                        violations.append(f"private symbol '{module}.{alias.name}'")
                    if module == "local_legends.engine" and alias.name != "balance":
                        violations.append(f"forbidden engine submodule '{alias.name}'")

    assert not violations, "Playtest harness boundary violated: " + "; ".join(violations)


def test_level_for_xp_uses_closed_form_formula_not_loop() -> None:
    prog_file = ENGINE_DIR / "progression.py"
    tree = ast.parse(prog_file.read_text(encoding="utf-8"), filename=str(prog_file))

    level_fn = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "level_for_xp"
        ),
        None,
    )
    assert level_fn is not None, "level_for_xp function not found in progression.py"

    loop_nodes = [
        node for node in ast.walk(level_fn) if isinstance(node, (ast.For, ast.While))
    ]
    assert not loop_nodes, "level_for_xp must be computed by formula, not a loop"
