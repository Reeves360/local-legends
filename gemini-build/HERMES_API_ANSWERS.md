# Local Legends — Hermes API Research Answers (HERMES_API_ANSWERS.md)

**Milestone:** Milestone 9 Phase A.5 — Hermes API Research (documentation only; no Phase B wiring yet)  
**Hermes Version Inspected:** `1.0.2` (git commit `750c82d8c6ea29fe0d431cd71d4baef86692eb64`, installed `2026-12-11T21:40:02.217864+00:00`)  
**Local Source Directory (Ground Truth):** `%LOCALAPPDATA%\hermes\hermes-agent`  
**Active Windows `HERMES_HOME` (`hermes_constants.py:76-80`):** `%LOCALAPPDATA%\hermes` (`%LOCALAPPDATA%\hermes` on Windows; `~/.hermes` on macOS/Linux — `~\.hermes` is legacy/non-default on Windows `1.0.2`)  
**Python Runtime Confirmed (`H-01`):** `requires-python = ">=3.11,<3.15"` (`pyproject.toml:15`), shipping Python **3.14** (`.cpython-314.pyc` present in local install). Local Legends' stdlib-only Python 3.11+ core is directly compatible with zero third-party dependencies.

---

## Summary & Local Source vs. Public Docs Comparison

| Question | Topic | Status | Confidence |
|---|---|---|---|
| **H-08** *(Priority #1)* | Distinguishing direct player input vs. LLM tool calls | **ANSWERED** | High |
| **H-02** | Plugin manifest, discovery, lifecycle & Python runtime | **ANSWERED** | High |
| **H-03** | Slash-command registration & pre-LLM interception | **ANSWERED** | High |
| **H-04** | LLM tool registration & schema enforcement | **ANSWERED** | High |
| **H-05** | Persistent per-plugin data directory outside plugin code | **ANSWERED** | High |
| **H-06** | System prompt & per-turn context injection for Sage | **ANSWERED** | High |
| **H-07** | Host sandbox, isolation modes & optional probes | **ANSWERED** | High |
| **H-09** | Active model metadata & mid-session model switching | **ANSWERED** | High |
| **H-10** | Output formatting, streaming `[Engine]` footer & error fallback | **ANSWERED** | High |

**Counts:** **9 ANSWERED**, **0 UNVERIFIED** (for API discovery against Hermes `1.0.2`; actual Phase B implementation and live in-Hermes smoke tests remain `UNVERIFIED` until Milestone 9 Phase B).

### Local Source vs. Public Documentation Agreement / Conflicts
1. **Official Hermes Docs (Agreement):** The official documentation site (`https://hermes-agent.nousresearch.com/docs`, built from the `NousResearch/hermes-agent` repository's `apps/docs/content/en/` tree) agrees with the installed `1.0.2` source on plugin directory layout (`~/.hermes/plugins/<name>/`), `plugin.yaml`, `def register(ctx):`, `ctx.register_tool(...)`, `ctx.register_command(...)`, `plugin_data_dir(...)`, `ctx.register_system_prompt_section(...)`, and lifecycle hooks (`pre_llm_call`, `transform_llm_output`).
2. **Correction to Prior Un-Cited Hermes Claims:** Earlier un-cited output mentioned `register(ctx)`, `ctx.register_tool`, and `@skill_view`. Direct inspection of `1.0.2` source proves:
   - `def register(ctx):` and `ctx.register_tool(...)` **do genuinely exist** (`hermes_cli/plugins.py:6-8`, `hermes_cli/plugins_context.py:302-345`).
   - `@skill_view` does **NOT** exist as a Python decorator anywhere in Hermes `1.0.2`. `skill_view` is a built-in LLM tool name (`agent/prompt_builder.py:183`); plugins bundle skills via `ctx.register_skill(...)` (`hermes_cli/plugins_context.py:927`).
3. **Conflict with Third-Party Web Summaries:** Some third-party web summaries of Hermes plugins show `@ctx.register_tool(...)` / `@ctx.register_command(...)` Python decorator syntax and `entrypoint: main:register` in `plugin.yaml`. That **conflicts** with Hermes `1.0.2` local source: both `ctx.register_tool(...)` and `ctx.register_command(...)` are **imperative methods** returning `PluginRegistration` (not decorators), and directory plugins load `__init__.py::register(ctx)`. Local `1.0.2` source is treated as ground truth below.

---

## H-08 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\run_inbound.py:1397-1402`
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\run_inbound_hooks.py:354-420`
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\session_commands.py:218-250`
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\run_plugin_injection.py:335-343`
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\platforms\event.py:129-131,332-342`
- `%LOCALAPPDATA%\hermes\hermes-agent\tools\registry.py:1027-1036`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugin_choices.py:81-96`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:2272-2279,2294-2325` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)

**Snippet:**
```python
# gateway/platforms/event.py:129-131, 332-342
    # May this event resolve gateway commands / control prompts? Proactive plugin events set False
    # so untrusted payload text stays conversational.
    allow_gateway_control: bool = True
    ...
    def is_command(self) -> bool:
        """Check if this is a command message (e.g., /new, /reset)."""
        return self.allow_gateway_control and self._command_text().startswith("/")

    def get_command(self) -> Optional[str]:
        """Extract command name if this is a command message."""
        if not self.is_command():
            return None

# gateway/run_plugin_injection.py:335-338
        event = MessageEvent(
            text=content, message_type=MessageType.TEXT, source=source, internal=True,
            allow_gateway_control=False,
            metadata={"hermes_plugin_id": plugin_id, "hermes_plugin_injection": True, ...},
        )

# gateway/run_inbound.py:1400-1402
        _handled, _result = await self._hm_dispatch_idle_commands(event, source, _quick_key)
        if _handled:
            return _result
```

**Answer:**
Hermes `1.0.2` enforces a **hard architectural separation** between direct player slash commands and LLM tool calls:
1. **Direct player slash commands** registered via `ctx.register_command("legends", handler)` are dispatched in `gateway/run_inbound.py:1400` -> `gateway/run_inbound_hooks.py:354-420` (and `gateway/session_commands.py:218-250` for CLI/TUI/Desktop) **before** the LLM agent loop starts. The handler returns text directly to the user without invoking the model.
2. **LLM tool calls** enter exclusively through `tools/calls.py` -> `tools/registry.py:dispatch` for functions registered via `ctx.register_tool(...)`. There is no built-in LLM tool that invokes in-session slash commands, and model text output containing `/legends ...` is never fed back into inbound command dispatch.
3. **Proactive / synthetic injections are blocked from commands:** `ctx.inject_message` constructs `MessageEvent(..., internal=True, allow_gateway_control=False)` (`gateway/run_plugin_injection.py:335-338`), which makes `event.is_command()` return `False` (`gateway/platforms/event.py:332-334`), so injected messages cannot trigger `/legends`.
4. **How `hermes_adapter` plugs in:**
   - Map callbacks invoked via `ctx.register_command("legends", ...)` to `EventOrigin.DIRECT_PLAYER` (`caller_source="player"`).
   - Map callbacks invoked via `ctx.register_tool(...)` to `EventOrigin.LLM_TOOL_CALL` (`caller_source="llm"`), and **never** register authority or persistence actions (`complete_quest`, `buy_item`, `equip_item`, `unequip_slot`, `save_profile`, `load_profile`, `recover_backup`) via `ctx.register_tool(...)`.
   - Keep `EventOrigin.UNKNOWN -> "llm"` (default-deny) in `hermes_adapter/contract.py`.
   - **Documented caveats:** (a) Another enabled in-process plugin with `pre_gateway_dispatch` rewrite privileges shares the host trust boundary and could rewrite `event.text`, though the LLM itself cannot call `pre_gateway_dispatch`. (b) For multi-user shared chats (non-V1), `source` is transport identity (`index.md:2272`); `ctx.ask_choice(question, choices)` (`plugin_choices.py:81-96`) is also available inside sync slash-command handlers if an optional interactive confirmation card is ever desired.

**Confidence:** **High** — verified directly across the inbound gateway command pipeline, `MessageEvent.is_command`, `run_plugin_injection.py`, and tool registry dispatch in local Hermes `1.0.2` source.

---

## H-02 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\install-stamp.json:1-16`
- `%LOCALAPPDATA%\hermes\hermes-agent\pyproject.toml:10-15`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_discovery.py:30,138-215,266-331`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_manifest.py:28-43`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_context.py:255-262`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins.py:6-8,138-141`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:43-57,3167-3184` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)

**Snippet:**
```python
# hermes_cli/plugins_discovery.py:30
ENTRY_POINT_GROUP = "hermes_agent.plugins"

# hermes_cli/plugins_manifest.py:28, 33-43
_VALID_PLUGIN_KINDS: set[str] = {"standalone", "backend", "exclusive", "platform", "model-provider"}
_KNOWN_MANIFEST_FIELDS: set[str] = {
    "name", "version", "description", "author", "requires_env", "provides_tools", "provides_hooks",
    "kind", "hooks", "label", "optional_env", "platforms", "external_dependencies",
    "pip_dependencies", "provides_browser_providers", "provides_web_providers",
    "manifest_version", "api_version", "requires_plugins", "python_dependencies", "config_schema",
    "license", "homepage", "tags", "capabilities", "emits", "listens", "hermes", "depends",
    "requires_hermes", "python_runtime", "provides_locales", "requires_auth", "oauth", "config_keys",
}
SUPPORTED_MANIFEST_VERSION = 2

# pyproject.toml:15
requires-python = ">=3.11,<3.15"
```

**Answer:**
- **Discovery locations:** `~/.hermes/plugins/<name>/` (user plugins, via `get_hermes_home() / "plugins"`), bundled `<repo>/plugins/<name>/`, opt-in project `./.hermes/plugins/<name>/` (only when `HERMES_ENABLE_PROJECT_PLUGINS=1`), or pip entry-point group `hermes_agent.plugins` (`pyproject.toml` `[project.entry-points."hermes_agent.plugins"]`).
- **Opt-in activation:** User standalone plugins are **disabled by default** until enabled via `hermes plugins enable <key>` (`plugins.enabled` allow-list; `plugins.disabled` deny-list takes precedence).
- **Manifest & Entry Point:** A directory plugin contains `plugin.yaml` (`manifest_version: 2`, `name: local-legends`, `kind: standalone`, `version`, `description`, `requires_hermes`, `provides_tools`, `provides_hooks`, `capabilities`) plus `__init__.py` exposing `def register(ctx):`.
- **Lifecycle hooks:** `register(ctx)` runs once at discovery; cleanup registers via `ctx.on_unload(callback)`. Session lifecycle hooks available via `ctx.register_hook(...)` include `on_session_open`, `on_session_start`, `on_session_end`, `on_session_finalize`, `on_session_reset`, and `on_session_delete`.
- **Validation tools built in:** `hermes plugins validate <path>` and `hermes plugins doctor <path>` run manifest, capability, and load checks against a temporary `HERMES_HOME`.
- **How `hermes_adapter` plugs in:** In Phase B, add a thin Hermes plugin entry point (`plugin.yaml` + `register(ctx)` wrapper calling `HermesHostAdapter` and registering `ctx.on_unload`), plus optional `hermes_agent.plugins` entry point in `pyproject.toml`. Zero third-party Python dependencies are required.

**Confidence:** **High** — verified directly from local `install-stamp.json`, `pyproject.toml`, `plugins_discovery.py`, `plugins_manifest.py`, and `plugins_context.py`.

---

## H-03 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_context.py:543-572`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugin_command_dispatch.py:13-41`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\commands.py:86-337,384-412`
- `%LOCALAPPDATA%\hermes\hermes-agent\gateway\run_inbound_hooks.py:354-420`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:2210-2293` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)

**Snippet:**
```python
# hermes_cli/plugins_context.py:543-563
    @_serialized_replacement
    def register_command(
        self, name: str, handler: Callable, description: str = "", args_hint: str = "",
        argument_mode: str | None = None, busy_policy: str | None = None,
    ) -> Optional[PluginRegistration]:
        ...
        clean = name.lower().strip().lstrip("/").replace(" ", "-")
        ...
        with _facade().suppress(Exception):  # reject if it conflicts with a built-in command
            from hermes_cli.commands import resolve_command, retired_command
            if resolve_command(clean) is not None or retired_command(clean) is not None:
                _facade().logger.warning("Plugin '%s' tried to register command '/%s' which conflicts "
                                         "with a built-in command. Skipping.", self.manifest.name, clean)
                return
```

**Answer:**
- **API:** `ctx.register_command("legends", handler=_handle_legends, description="Local Legends RPG commands", args_hint="<subcommand> [args...]", argument_mode="mixed")`.
- **Collision check against `COMMAND_REGISTRY` and `RETIRED_COMMANDS`:** `legends` does **not** collide with any built-in or retired Hermes command (`hermes_cli/commands.py:86-337,384-412`). By contrast, bare names like `/status`, `/save`, `/profile`, `/help`, and retired `/switch` **do** collide and would be rejected — confirming that Local Legends' namespaced `/legends <subcommand>` design is required and collision-free.
- **Handler contract:** `def _handle_legends(raw_args: str, *, session_id: str = "", session_key: str = "", platform: str = "", source=None) -> str:` (sync or async; Hermes inspects declared kwargs in `plugin_command_dispatch.py:13-41`). It receives everything after `/legends`, runs **before** the LLM loop across CLI, TUI, Desktop, and gateway messaging platforms, and returns plain text (`str | None`) directly to the player without invoking the LLM. Do **not** `print()` (handlers execute inside the gateway process).
- **How `hermes_adapter` plugs in:** `HermesHostAdapter.register_command_handler` calls `ctx.register_command("legends", ...)` and reconstructs `f"/legends {raw_args}".strip()` to feed into `LocalLegendsSession.handle_text_command(..., origin=EventOrigin.DIRECT_PLAYER)`.

**Confidence:** **High** — verified directly in `plugins_context.py`, `commands.py`, `plugin_command_dispatch.py`, and `run_inbound_hooks.py`.

---

## H-04 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_context.py:302-345`
- `%LOCALAPPDATA%\hermes\hermes-agent\tools\registry.py:978-992,1027-1036`
- `%LOCALAPPDATA%\hermes\hermes-agent\tools\arg_validation.py:70-115`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:3226-3265` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)

**Snippet:**
```python
# hermes_cli/plugins_context.py:302-307
    def register_tool(
        self, name: str, toolset: str, schema: dict, handler: Callable,
        check_fn: Callable | None = None, requires_env: list | None = None, is_async: bool = False,
        description: str = "", emoji: str = "", override: bool = False,
        default_platforms: tuple[str, ...] | list[str] = (),
    ) -> Optional[PluginRegistration]:

# tools/arg_validation.py:70-86, 103-113
def _closed_schema_refusal(entry: Optional[ToolEntry], args: Any) -> Optional[str]:
    if entry is None or not isinstance(args, dict) or registry.is_builtin(entry):
        return None
    params = entry.schema.get("parameters")
    ...
    if (not isinstance(properties, dict) or params.get("additionalProperties") is not False
            or any(key in params for key in _OPEN_ROOT_KEYWORDS)):
        return None
    unknown = [key for key in args if key not in properties]
    ...
    return tool_error(f"{', '.join(unknown)}: not a parameter of {entry.name}. The tool was NOT invoked. "
                      f"Valid parameters: {valid}.{unwrap}")
```

**Answer:**
- **API:** `ctx.register_tool(name=spec.name, toolset="local_legends", schema={"name": spec.name, "description": spec.description, "parameters": spec.parameters}, handler=handler, description=spec.description)`. Hermes wraps `schema` into OpenAI `{"type": "function", "function": schema}` (`tools/registry.py:978-992`).
- **Handler contract:** `def handler(args: dict, **kwargs) -> str:` — **must** return a JSON string (`json.dumps(...)`) and catch exceptions internally (`index.md:3228-3264`). Error payloads are bounded at 2,048 chars by `_bound_json_error_result`.
- **CRITICAL Schema Enforcement Finding (`tools/arg_validation.py:70-115`):**
  - Because Local Legends' generated tool schemas set `"additionalProperties": False` at the top level (`hermes_adapter/tools.py`), Hermes's `_closed_schema_refusal` **will** pre-reject undeclared top-level keys (including injected `xp`, `gold`, `level`, `price`) before invoking the handler.
  - **However**, for non-builtin plugin tools, `_closed_parameters(entry)` returns `None`, meaning Hermes does **NOT** validate `required` keys, field types, enum values, or nested objects (`appearance`). Local Legends' own `engine/validation.py` + `engine/dispatcher.py` validation **must remain active** (defense in depth).
- **How `hermes_adapter` plugs in:** `HermesHostAdapter.register_tools` iterates exclusively over `hermes_adapter.tools.LLM_TOOL_SPECS` (the 9 read-only and conversational tools — zero authority/persistence tools) and registers each via `ctx.register_tool(...)`, routing handler calls to `LocalLegendsSession.handle_llm_tool_call(tool_name, args, origin=EventOrigin.LLM_TOOL_CALL)` and serializing the structured `ActionResult` as a JSON string.

**Confidence:** **High** — verified directly in `plugins_context.py`, `tools/registry.py`, and `tools/arg_validation.py`.

---

## H-05 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\plugins\plugin_storage.py:21-47`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_state.py:134-195`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:52` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)

**Snippet:**
```python
# plugins/plugin_storage.py:27-35
def plugin_data_dir(name: str) -> Path:
    """Return (and create) ``<hermes home>/plugin-data/<name>/``; resolves ``get_hermes_home()`` on
    every call so it follows the active profile — don't cache across profile switches.

    Raises ``FileNotFoundError`` when the active named profile was deleted or renamed (a session
    still bound to it) instead of recreating that profile's home."""
    from hermes_constants import get_hermes_home, mkdir_under_hermes_home
    return mkdir_under_hermes_home(get_hermes_home() / "plugin-data" / _validate_name(name))
```

**Answer:**
- **API:** `from plugins.plugin_storage import plugin_data_dir` -> `plugin_data_dir("local-legends")` returns and creates `<HERMES_HOME>/plugin-data/local-legends/` (on default profile: `~/.hermes/plugin-data/local-legends/`).
- **Update & Profile Isolation Guarantees:** This directory lives outside `<HERMES_HOME>/plugins/<name>/`, survives `hermes plugins update` and `hermes plugins remove`, and automatically follows the active Hermes profile (`get_hermes_home()` is resolved on every call — the adapter must call `plugin_data_dir("local-legends")` per operation/session rather than caching at import time across profile switches).
- *(Note: Hermes also offers `ctx.state`, a 10 MiB quota-bounded JSON KV store at `<HERMES_HOME>/plugin-data/<namespace>/state.json` via `hermes_cli/plugins_state.py:134-195`, but `plugin_data_dir("local-legends")` is the exact fit for Local Legends because `storage/save_store.py` already owns atomic `profile.json`, rolling `profile.json.bak`, and `backups/profile.v{N}.{ts}.bak` migrations.)*
- **How `hermes_adapter` plugs in:** `HermesHostAdapter.get_persistent_data_dir()` calls `plugin_data_dir("local-legends")` (unless overridden by `LOCAL_LEGENDS_SAVE_DIR`) and passes it as `explicit_dir` to `storage.save_store`.

**Confidence:** **High** — verified directly in `plugins/plugin_storage.py`.

---

## H-06 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_context.py:871-896`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_dispatch.py:738-803`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\system_prompt.py:87-142`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\turn_context.py:934-996`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\user-guide\features\hooks.md:402-447,705-755` (`https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks`)

**Snippet:**
```python
# hermes_cli/plugins_context.py:871-876
    def register_system_prompt_section(
        self, id: str, content: str | Callable[[Mapping[str, Any]], str], *,
        position: str = "after_memory", max_chars: int = DEFAULT_SYSTEM_PROMPT_SECTION_MAX_CHARS,
    ) -> PluginRegistration:

# agent/turn_context.py:947-959, 977-982
        _pre_results = _invoke_hook(
            "pre_llm_call",
            session_id=agent.session_id,
            task_id=effective_task_id,
            turn_id=turn_id,
            user_message=original_user_message,
            conversation_history=list(messages),
            is_first_turn=(not bool(conversation_history)),
            model=agent.model,
            platform=getattr(agent, "platform", None) or "",
            parent_session_id=getattr(agent, "_parent_session_id", None) or "",
            sender_id=getattr(agent, "_user_id", None) or "",
        )
        ...
            if isinstance(r, dict) and r.get("context"):
                _piece = str(r["context"])
```

**Answer:**
Hermes `1.0.2` provides **two complementary, cache-friendly prompt surfaces** that match Local Legends' static-persona + dynamic-snapshot split cleanly:
1. **Static Sage Persona Prompt (frozen once per session):** `ctx.register_system_prompt_section("local-legends.sage-persona", build_sage_system_prompt(), position="after_memory", max_chars=2000)`.
   - Constraints: `position="after_memory"` is the only anchor; hard cap `4,000` chars per section and `8,000` chars aggregate across all plugins (`MAX_SYSTEM_PROMPT_SECTION_CHARS = 4000`). Rendered once at session creation and frozen verbatim across turns/compaction/resume to preserve prompt KV caching. Local Legends' Sage persona (~1,452 chars) fits comfortably under the 4,000-char limit.
2. **Dynamic Compact State Snapshot (refreshed once per turn):** `ctx.register_hook("pre_llm_call", _inject_state_snapshot)` returning `{"context": build_state_snapshot(profile)}`.
   - Fires once per turn before the tool-calling loop (`agent/turn_context.py:934-996`), appending `context` to the API-bound user message (leaving the cached system prompt byte-stable). Local Legends' compact snapshot is capped at `1,200` chars, avoiding disk spill (`hook_output_spill`).
- **How `hermes_adapter` plugs in:** Split `set_system_prompt_context` cleanly in Phase B: register the static Sage persona via `ctx.register_system_prompt_section(...)`, and supply the live state snapshot + `[LAST ENGINE RESULT]` summary per turn via `ctx.register_hook("pre_llm_call", ...)`.

**Confidence:** **High** — verified directly in `plugins_context.py`, `plugins_dispatch.py`, `agent/system_prompt.py`, and `agent/turn_context.py`.

---

## H-07 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugin_isolation.py:1-145,249-260`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\catalog-submission.md:146-199` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins/catalog-submission`)

**Snippet:**
```python
# hermes_cli/plugin_isolation.py:36-38, 107-117
ISOLATION_IN_PROCESS = "in_process"
ISOLATION_HOST = "host"
_ISOLATION_MODES = frozenset({ISOLATION_IN_PROCESS, ISOLATION_HOST})

def isolation_mode(config: Optional[Mapping[str, Any]] = None) -> str:
    """``plugins.isolation`` for the active profile; an unknown value warns and means in-process."""
    if os.environ.get(HOST_PROCESS_ENV) == "1":
        return ISOLATION_IN_PROCESS
    raw = _plugins_config(config).get("isolation", ISOLATION_IN_PROCESS)
```

**Answer:**
- **Isolation Modes:** Hermes `1.0.2` supports `plugins.isolation: in_process` (the **default**, importing the plugin directly into the Hermes Python process with normal stdlib access) and `plugins.isolation: host` (running third-party plugin code in a separate per-profile child process, optionally wrapped in a user-configured sandbox argv prefix `plugins.host.launcher`).
- **Host-Isolation Compatibility:** None of the `ctx` methods Local Legends requires (`register_command`, `register_tool`, `register_system_prompt_section`, `register_hook`, `on_unload`, `plugin_data_dir`) appear in `HOST_UNSUPPORTED_CTX_METHODS` (`plugin_isolation.py:43-57`), so Local Legends will run cleanly in **both** `in_process` and `host` isolation modes.
- **Catalog & Security Rules for Probes:** Catalog submission rules (`catalog-submission.md:146-199`, rules 9, 12, 13) forbid monkey-patching Hermes core, forbid bypassing approvals or spawning YOLO shells, and require disclosing any localhost network calls, subprocesses, or reads outside plugin data in the README/PR.
- **How `hermes_adapter` plugs in:** V1 requires **zero** automated probes because all 45 core quests and 4 bounties already work via `structured_evidence` and `player_attestation`. If optional read-only probes (e.g., `shutil.which` or localhost `127.0.0.1` HTTP GET) are added later, they must use strict short timeouts, never use `shell=True`, be disclosed in `README.md`, and degrade cleanly to `structured_evidence`/`player_attestation` if blocked by a `plugins.host.launcher` sandbox.

**Confidence:** **High** — verified directly in `hermes_cli/plugin_isolation.py` and `catalog-submission.md`.

---

## H-09 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\system_prompt.py:87-100`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\turn_context.py:947-959`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\turn_api_request.py:85-110`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins.py:114-210`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\user-guide\features\hooks.md:428-435,461-466,474,490` (`https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks`)

**Snippet:**
```python
# agent/system_prompt.py:87-100
def _plugin_session_info(agent: Any) -> dict[str, str]:
    """Return immutable-at-render-time metadata exposed to prompt sections."""
    ...
    info = {k: str(getattr(agent, k, None) or "") for k in ("session_id", "model", "provider", "platform")}
    info.update(profile_name=_active_profile_name(agent, _ambient_plugin_profile_name), cwd=cwd,
                conversation_id=conversation_id(agent))
    from hermes_cli.plugin_session import session_client
    client = session_client() or {}
    info.update(client=client.get("name", ""), client_version=client.get("version", ""))
    return info

# agent/turn_api_request.py:94-106
                model=agent.model,
                provider=agent.provider,
                base_url=agent.base_url,
                api_mode=agent.api_mode,
                ...
                tool_count=len(agent.tools or []),
                approx_input_tokens=approx_tokens,
                request_char_count=total_chars,
                max_tokens=agent.max_tokens,
```

**Answer:**
- **What Hermes exposes:**
  - `register_system_prompt_section` callable receives a read-only `session_info` mapping with `model`, `provider`, `platform`, `session_id`, `conversation_id`, `profile_name`, `cwd`, `client`, `client_version`.
  - `pre_llm_call` receives the live `model`, `platform`, `session_id`, `is_first_turn`, `sender_id` on **every** turn.
  - `pre_api_request` receives `model`, `provider`, `base_url`, `api_mode`, `max_tokens`, `approx_input_tokens`, `request_char_count`, `tool_count`.
- **What Hermes does NOT expose (honest gap in Hermes API):**
  - Neither `session_info`, `pre_llm_call`, nor `pre_api_request` passes `context_length` or a `supports_tool_calling` capability flag (`context_length` is only passed on provider failures in `transform_api_error_classification`, `hooks.md:474`).
  - `VALID_HOOKS` (`hermes_cli/plugins.py:114-210`) has **no** dedicated `on_model_switch` hook, and `pre_command` explicitly documents that `/model` does not fire `pre_command` on TUI/Desktop (`hooks.md:490`). However, because `pre_llm_call` passes the active `model` on every turn, a plugin can passively observe mid-session model changes between turns.
- **How `hermes_adapter` plugs in:** Do not depend on `context_length` or `supports_tool_calling` probing from Hermes. Local Legends' combined persona + snapshot prompt (~1,842 chars, hard-capped under 3,000 chars) already fits modest 4K–8K local models unconditionally, and `/legends ...` commands work with zero tool calling. Optionally log `model` changes observed in `pre_llm_call` for diagnostics.

**Confidence:** **High** — verified directly across `agent/system_prompt.py`, `agent/turn_context.py`, `agent/turn_api_request.py`, and `hermes_cli/plugins.py`.

---

## H-10 — ANSWERED

**Evidence:**
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_context.py:841-843`
- `%LOCALAPPDATA%\hermes\hermes-agent\hermes_cli\plugins_dispatch.py:633-685`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\turn_finalizer.py:523-597,926-938`
- `%LOCALAPPDATA%\hermes\hermes-agent\agent\api_request_hooks.py:163-198`
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\developer-guide\plugins\index.md:2215-2277` (`https://hermes-agent.nousresearch.com/docs/developer-guide/plugins`)
- `%LOCALAPPDATA%\hermes\hermes-agent\apps\docs\content\en\user-guide\features\hooks.md:463,467,477` (`https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks`)

**Snippet:**
```python
# hermes_cli/plugins_context.py:841-843
    def register_hook(self, hook_name: str, callback: Callable, *, hold_stream: bool = False) -> PluginRegistration:
        """Register a lifecycle hook callback (``PluginDispatchMixin.track_hook``)."""
        return self._manager.track_hook(self, hook_name, callback, hold_stream=hold_stream)

# agent/turn_finalizer.py:548-561, 564
    payload = dict(response_text=final_response, session_id=agent.session_id or "", model=agent.model,
                   platform=platform, turn_id=turn_id)
    held = getattr(agent, "_held_transforms", None) if getattr(agent, "_hold_stream", False) else None
    if held:
        rewrite = _run_held_transforms(held, payload, logger)
    else:
        # First hook to return a string wins; None/empty leaves the text unchanged.
        rewrite = next((r for r in _invoke_hook_safely("transform_llm_output", logger, **payload)
                        if isinstance(r, str) and r), None)
    if rewrite:
        pre_transform, final_response, transformed = final_response, rewrite, True
...
HELD_TRANSFORM_FAILED_REPLY = "This reply was withheld: the plugin that rewrites replies in this session failed."
```

**Answer:**
- **Plain-text / Markdown output from slash commands:** `ctx.register_command("legends", ...)` returns `str | None` directly to the user on CLI, TUI, Desktop, Telegram, Discord, etc., bypassing the LLM completely. Local Legends' plain-text/Markdown-safe (zero ANSI) `sage/renderer.py` output works unmodified across all surfaces.
- **Guaranteed `[Engine]` footer & fallback on LLM turns:** Register `ctx.register_hook("transform_llm_output", _attach_engine_footer, hold_stream=True)`.
  - Setting `hold_stream=True` buffers streaming replies until the plugin inspects `response_text`, allowing `hermes_adapter` to append the deterministic `[Engine]` footer (when a Local Legends tool ran in that `turn_id`) or substitute `sage/renderer.py`'s fallback when the model's reply is empty/oversized — **before** the user sees it and **before** Hermes persists the assistant message to SQLite (`agent/turn_finalizer.py:529-534`).
  - **Fail-closed warning:** Under `hold_stream=True`, if the callback raises or times out, Hermes withholds the reply with `HELD_TRANSFORM_FAILED_REPLY` (`agent/turn_finalizer.py:564`). Therefore the callback must catch all exceptions internally and return `None` when no Local Legends tool ran in that turn (leaving non-game turns completely untouched).
- **Provider errors & offline playability:** `api_request_error` (`agent/api_request_hooks.py:163-198`) and `on_session_end` (`agent/turn_finalizer.py:926-938`) are observer-only hooks (return values ignored), so a plugin cannot replace a failed provider reply via those hooks. However, because every authority command and MUD view runs through `/legends ...` (zero LLM calls), the game remains 100% playable even if the local LLM endpoint is down, slow, or erroring.

**Confidence:** **High** — verified directly in `plugins_context.py`, `plugins_dispatch.py`, `agent/turn_finalizer.py`, and `agent/api_request_hooks.py`.
