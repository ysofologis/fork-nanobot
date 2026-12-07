# Custom Features — YS Nanobot (Technical Reference)

This document is the authoritative technical reference for the custom
features implemented on the `ys-nanobot/improvements` branch. It exists for
one purpose: **make every future merge/rebase from upstream `main` predictable
and painless** — you should never have to reverse-engineer a conflict, wonder
whether a feature survived a merge, or rediscover where a feature hooks in.

> **Status note (post-2026-10-19 merge):** Upstream commit `8f6a5594f`
> ("refactor(session): centralize state ownership in SQLite") replaced the
> JSONL session store with a SQLite store, eliminating the runtime-checkpoint
> API entirely. As a result **Feature 4b (checkpoint sidecar)** and
> **Feature 6 (async-fire-and-forget session save)** were **retired** — they
> targeted JSONL-on-disk semantics that no longer exist. Feature 4a (the
> tool-results offload dir) is unaffected and survives intact. See §4.6 and
> §6.6 below for the full retirement rationale.

Use it as a merge playbook, not just a catalog. Each feature section lists:

1. **Motivation & design** — why the feature exists and how it works.
2. **Exact code contracts** — function signatures, data structures, on-disk
   schemas (accurate to the current tree).
3. **Integration points** — the exact spots where the feature touches upstream
   code (these are the only places conflicts can occur).
4. **Merge risk** — where upstream churn is likely, and how to react.
5. **Conflict-resolution playbook** — what to do when a conflict appears.

The last two sections are the **step-by-step merge procedure** and the
**quick conflict checklist** — run through both on every merge from `main`.

---

## 0. Branch Topology (read this first)

```
origin/main (upstream, HKUDS/nanobot)
   └── b397409e "Merge branch 'main'"      ← latest main pulled in
        └── dce0b7e4 Enable channel prompt       ┐
        └── 0cab9aca Enable session packing      │ 6 feature commits
        └── 4e35a71e Fix chat interrupt keys     │ (authored by Yiannis)
        └── ce741ce6 Apply CLI monitor to agent.py
        └── be5e1b74 Add /pack-summarize ...
        └── 21fdb386 docs: merge-safety reference
        └── perf(tools): cut per-tool-call disk latency   ← Feature 4 (perf)
        └── feat(prompt): add /prompt launcher + /prompt-list   ← Feature 5 (new)
             = fork/ys-nanobot/improvements  ← current HEAD (ys-nanobot/improvements)
```

- The canonical home of these features is the **fork remote** branch
  `fork/ys-nanobot/improvements` — it is exactly `latest-main + 8 feature
  commits` (8 original + the async-save feature).
- The local `ys-nanobot/improvements` branch **fast-forwards** onto it (a pure
  fast-forward; never a divergent merge). If they ever diverge, the fork branch
  wins and the local branch should be reset to it. The async-save feature
  adds a 6th mergeable commit on top of Features 1–5.
- The local `main` branch and `origin/main` **must stay untouched** — they are
  pure upstream. All feature work lives on `ys-nanobot/improvements`.
- Legacy feature branches (`feat/channel-prompt`, `feat/cli-cancel-interrupt`,
  `feat/perf-improvements`) are **historical only**; their content is already
  folded into the fork branch, adapted to the refactored CLI
  (`nanobot/cli/agent.py` replaced `nanobot/cli/commands.py`). Do not cherry-pick
  from them — use the fork branch as the single source of truth.

> **Known gotcha from the 2026-08-17 merge:** upstream `main` was *already*
> merged (HEAD was 0 behind `origin/main`) but the features were **not** on the
> local branch. The "merge" was actually a fast-forward to `fork/ys-nanobot/
> improvements`. Before any merge, check **both** directions:
> `git rev-list --left-right --count HEAD...origin/main` (expect `N 0`) and
> confirm the features exist (`git log --oneline HEAD..fork/ys-nanobot/improvements`
> should be empty after the fast-forward).

---

## Feature 1: Channel-Specific System Prompts

**Status:** Merged into `ys-nanobot/improvements` (commit `dce0b7e4`)

### 1.1 Motivation & design

Upstream only supports one static bootstrap prompt set (AGENTS.md / SOUL.md /
USER.md) for all channels. This feature lets each channel (assistant, telegram,
discord, slack, …) inject an **additional system prompt** that acts as an
authoritative persona override **before** the workspace bootstrap files.

Channel prompts are plain Markdown files at:

```
{workspace}/prompts/system_prompts/channel_{channel_name}.md
```

Prompt insertion order (top → bottom):

```
Runtime identity → Workspace → Platform Policy
  → Channel Prompt ({channel})      ← NEW (only if the file exists)
  → AGENTS.md → SOUL.md → USER.md
  → Tool Contract → Memory / Skills / Recent History / Summary
```

If the file is missing or blank, the feature is a **silent no-op** — the prompt
chain is byte-identical to upstream.

### 1.2 Exact code contracts

**`nanobot/agent/context.py` — new static method (line 204):**

```python
@staticmethod
def _load_channel_prompt(channel: str | None, workspace: Path) -> str:
    """Load {workspace}/prompts/system_prompts/channel_{channel}.md
    wrapped in a '## Channel Prompt ({channel})' header, or '' if
    channel is None, the file is missing, or the file is blank."""
    if not channel:
        return ""
    prompt_path = workspace / "prompts" / "system_prompts" / f"channel_{channel}.md"
    if prompt_path.is_file():
        content = prompt_path.read_text(encoding="utf-8").strip()
        if content:
            return f"## Channel Prompt ({channel})\n\n{content}"
    return ""
```

**`nanobot/agent/context.py` — call site inside `build_system_prompt()` (lines 84–87):**

```python
# Channel-specific prompt loaded before AGENTS.md et al.
channel_prompt = self._load_channel_prompt(channel, root)
if channel_prompt:
    parts.append(channel_prompt)
```

`channel` flows in as the `channel: str | None` keyword of
`build_system_prompt()` (already existed upstream — the feature only *uses* it).

**`nanobot/command/builtin.py` — channel line in `_model_command_status()` (lines 432–434):**

```python
if session_key and ":" in session_key:
    channel_name = session_key.split(":", 1)[0]
    lines.insert(1, f"- Channel: `{channel_name}`")
```

`cmd_model()` (line 439) already passed `session_key=ctx.key` — this was the
only signature change needed; the `session_key` parameter of
`_model_command_status()` is optional, so all other callers are untouched.

### 1.3 Integration points (only places conflicts can occur)

| File | Location | What conflicts |
|------|----------|----------------|
| `nanobot/agent/context.py` | `build_system_prompt()` lines 84–87 | Upstream refactor of prompt assembly |
| `nanobot/agent/context.py` | new method at line 204 | Collision only if upstream adds a same-named method |
| `nanobot/command/builtin.py` | `_model_command_status()` lines 432–434 | Upstream rewrites model status formatting |

### 1.4 Merge risk

- **Low–Medium.** The two touch points are small and isolated.
- **Highest risk:** upstream refactoring `build_system_prompt()` (e.g. changing
  `parts` handling, moving bootstrap loading, or changing the identity call).
- `_load_channel_prompt` itself is static and self-contained — it survives any
  upstream change as long as the call site is re-placed correctly.

### 1.5 Conflict-resolution playbook

1. If `build_system_prompt()` changed: re-locate the call site. It must sit
   **after** the identity part is appended and **before** the bootstrap files
   part (`_load_bootstrap_files` / `parts.append(bootstrap)`).
2. If `_load_channel_prompt` is missing: re-add the whole static method verbatim.
3. If the model-status code changed: re-add the `if session_key and ":" in
   session_key:` block, keeping `insert(1, ...)` so the Channel line renders
   right after the "## Model" header.
4. Verify with the checklist in §6 (commands) and the merge guard:

```
Search for _load_channel_prompt in nanobot/agent/context.py.
If missing → re-add the method AND the call site in build_system_prompt().
```

---

## Feature 2: Session Pack — Topic-based History Packaging

**Status:** Merged into `ys-nanobot/improvements` (commits `0cab9aca`, `be5e1b74`)

### 2.1 Motivation & design

Upstream sessions are flat, keyed by opaque session keys. This feature
introduces a **pack** concept: a topic-based group of numbered sessions,
addressable with the key grammar `channel:topic#NN`.

Packs persist on disk under:

```
{workspace}/sessions/packs/{topic}/
├── pack.json        # metadata (see schema below)
├── summary.md       # written by /pack-summarize
├── 01.md            # numbered session files (SESSION_FILE_GLOB)
└── 02.md
```

Commands added: `/pack <topic>`, `/pack-list`, `/pack-search <q>`,
`/pack-summarize [<topic>]`.

### 2.2 Session key grammar (the contract everything hinges on)

**`nanobot/session/pack.py` — `_SESSION_KEY_RE` (lines 27–31):**

```python
_SESSION_KEY_RE = re.compile(
    r"^(?:(?P<channel>[a-zA-Z0-9_-]+):)?"
    r"(?P<name>[a-zA-Z0-9_/-]+?)"
    r"(?:#(?P<idx>\d+))?$"
)
```

Parsed forms (from `parse_session_key` docstring):

| Input | `channel` | `session_name` | `index` |
|---|---|---|---|
| `assistant:nanobot-features#01` | `assistant` | `nanobot-features` | 1 |
| `nanobot-features#01` | `None` | `nanobot-features` | 1 |
| `assistant:nanobot-features` | `assistant` | `nanobot-features` | 0 |
| `plain-session` | `None` | `plain-session` | 0 |

**Public API of `nanobot/session/pack.py` (89 lines, frozen dataclass):**

```python
@dataclass(frozen=True)
class SessionPackKey:
    channel: str | None
    session_name: str
    index: int = 0

def parse_session_key(key: str) -> SessionPackKey:   # raises ValueError on no match
def format_session_key(pack: SessionPackKey) -> str: # reverse; #NN zero-padded 2
def has_pack_index(key: str) -> bool                 # True if '#NN' suffix present
```

### 2.3 On-disk metadata schema (`pack.json`)

Written by `PackManager._init_meta()` / `store()` / `summarize()`:

```json
{
  "session_name": "topic",
  "channel": "assistant",
  "created": "2026-07-29T00:58:33+00:00",
  "updated": "2026-07-29T00:58:33+00:00",
  "session_count": 2,
  "indices": [1, 2],
  "summary": "…(first 500 chars of summary)…",
  "keywords": [],
  "status": "active"
}
```

### 2.4 `PackManager` API contract (`nanobot/session/pack_manager.py`)

```python
class PackManager:
    def __init__(self, workspace: Path) -> None:        # root = workspace/"sessions"/"packs"
    def resolve(self, key: str) -> dict[str, Any]:       # parse, mkdir -p, read-or-init pack.json
    def store(self, content: str, key: str) -> dict[str, Any]:  # write {idx:02d}.md, bump meta
    def get_pack(self, name: str) -> dict[str, Any] | None:     # read pack.json (+session_name)
    def list_packs(self) -> list[dict[str, Any]]:        # sorted by name
    def search(self, query: str) -> list[dict[str, Any]]:# relevance-ranked, see below
    def delete_pack(self, name: str) -> bool:            # shutil.rmtree
    def summarize(self, name: str, summary_text: str = "") -> dict[str, Any]:  # writes summary.md
    def get_summary(self, name: str) -> str | None
```

Constants: `PACKS_DIRNAME = "packs"`, `PACK_META_FILENAME = "pack.json"`,
`SESSION_FILE_GLOB = "[0-9][0-9].md"`.

`search()` returns dicts of shape
`{"session_name", "match_type", "snippet", "score"}` with `match_type` in
`{"title" (0.9), "keyword" (0.7), "summary" (0.6), "body" (0.3)}`, sorted by
score descending. It is a **simple case-insensitive substring scan** (no
indexing) — if upstream ever adds a full-text index, this is the method to
adapt.

### 2.5 Command handlers (`nanobot/command/pack_cmds.py`, 173 lines)

| Symbol | Line | Behavior |
|---|---|---|
| `_pack_manager(ctx)` | 21 | Resolves workspace from `ctx.loop.workspace` (falls back to `ctx.loop.context.workspace`); returns `None` → handlers return an error string |
| `_next_index(pm, name)` | 32 | `max(meta["indices"]) + 1`, or 1 if empty/missing |
| `_format_pack_table(packs)` | 43 | Markdown table of `Name │ Sessions │ Updated │ Status` |
| `async cmd_pack(ctx) -> str` | 64 | Builds `channel:topic#NN` from current key's channel + next index; calls `pm.resolve()` |
| `async cmd_pack_list(ctx) -> str` | 101 | `pm.list_packs()` → table |
| `async cmd_pack_search(ctx) -> str` | 110 | `pm.search(query)` → ranked results |
| `async cmd_pack_summarize(ctx) -> str` | 135 | `pm.summarize()` with optional explicit text |

Handlers return `str` (not `OutboundMessage`) and are registered via
`router.exact/prefix` in `builtin.py` (see §2.6).

### 2.6 Integration points in `nanobot/command/builtin.py`

| Location | Lines | What |
|----------|-------|------|
| Import | 17 | `from nanobot.session.pack import parse_session_key` |
| `/status` pack section | 321–362 | `parse_session_key(ctx.key)` → `PackManager` → pack details appended to status |
| Command registration | 1143–1151 | lazy `from nanobot.command.pack_cmds import ...` + `router.exact/prefix` for all four commands |

`nanobot/session/__init__.py` (lines 4–8) re-exports
`SessionPackKey, format_session_key, has_pack_index, parse_session_key,
PackManager` — if upstream changes `session/__init__.py` exports, preserve these.

### 2.7 Merge risk

- **Low** for the new files (`pack.py`, `pack_manager.py`, `pack_cmds.py`) —
  they have no upstream counterpart.
- **Medium** for `builtin.py`: the import line, the `/status` block, and the
  registration block all sit inside heavily-trafficked upstream code. Upstream
  additions to `register_builtin_commands()` are the most common conflict.

### 2.8 Conflict-resolution playbook

1. **Never lose the new files.** `pack.py`, `pack_manager.py`, `pack_cmds.py`
   are self-contained; keep them verbatim.
2. **Registration:** upstream frequently appends new command registrations in
   `register_builtin_commands()`. The pack lines must be re-appended **after**
   the upstream registrations (they end with `router.prefix("/pack-summarize ", ...)`).
3. **Import:** keep `from nanobot.session.pack import parse_session_key` at the
   top of `builtin.py`; if upstream adds conflicting imports, merge them.
4. **`/status` block:** the `pack_section` block is wrapped in
   `with suppress(Exception):` so a resolution mismatch degrades to no-op rather
   than crashing `/status`. Keep that pattern.
5. Verify with §6 + merge guard:

```
After rebase, verify:
1. nanobot/session/pack.py and nanobot/session/pack_manager.py exist.
2. 'from nanobot.session.pack import parse_session_key' is in builtin.py.
3. All four /pack* registrations present in register_builtin_commands().
4. The /status pack_section block is present in cmd_status().
```

---

## Feature 3: CLI Cancel/Interrupt — Escape cancels turn, Ctrl+C force-exits

**Status:** Merged into `ys-nanobot/improvements` (commits `40e1eb48`,
`4e35a71e` "Fix chat interrupt keys", `ce741ce6` "Apply to refactored agent.py")

### 3.1 Motivation & design

During interactive `nanobot agent` mode, while the agent is generating or
running tools, the user needs keyboard control:

- **Escape** → cancel the current turn (equivalent to typing `/stop`), stay in
  the app.
- **Ctrl+C** → force-exit the whole app from any state.

The design uses a **background daemon thread** that puts the terminal into
**input-raw mode** and polls stdin with `select.poll()`.

> **Critical implementation detail (why not `tty.setraw()`):**
> `tty.setraw()` clears **OPOST** (output processing), disabling `\n` → `\r\n`
> translation — output "staggers" rightward while the monitor is active.
> This module only modifies **input** flags (clears `ICANON`, `ECHO`, `ISIG`,
> …) and **preserves output flags**, so rendering is unaffected. Do not
> "simplify" this back to `tty.setraw()`.

State coverage:

| State | Escape | Ctrl+C |
|---|---|---|
| Processing (turn active) | monitor → `/stop` on bus → turn cancels | monitor → shutdown events → clean exit |
| At prompt (idle) | no-op | existing SIGINT handler → "Goodbye!" → exit |

### 3.2 `watch_control_keys` contract (`nanobot/cli/input_monitor.py`, 160 lines)

```python
def watch_control_keys(
    *,
    on_escape: Callable[[], None] | None = None,
    on_ctrl_c: Callable[[], None] | None = None,
    stop_event: asyncio.Event,
    poll: float = 0.15,
) -> threading.Thread:   # daemon; returns None if stdin is not a TTY or stop_event already set
```

- Recognizes only `\x1b` (Escape) and `\x03` (Ctrl+C); all other bytes are
  discarded. Detection is byte-presence in each 64-byte read, so callbacks may
  fire once per read containing the byte.
- The thread **saves** `termios.tcgetattr(fd)`, applies input-raw config,
  loops `select.poll()` while `not stop_event.is_set()`, and restores attrs in
  a `finally` block (terminal safety on every exit path).
- **Callbacks run on the background thread.** Bridge to the async loop with
  `asyncio.run_coroutine_threadsafe(coro, loop)`.
- Module is stdlib-only (`asyncio`, `os`, `select`, `sys`, `threading`,
  `termios`, `tty` — `termios` imported lazily inside the function for
  Windows-safe module import).

### 3.3 Wiring in `nanobot/cli/agent.py` (`run_interactive()`)

| Location | Lines | What |
|----------|-------|------|
| Imports | 244–245 | `InboundMessage`; `from nanobot.cli.input_monitor import watch_control_keys` |
| Events | 279, 284–286 | `turn_done`, `shutdown_requested`, `monitor_stop` (asyncio.Event); `_interactive_loop = asyncio.get_running_loop()` |
| `_publish_stop_command()` | 288–295 | `bus.publish_inbound(InboundMessage(channel=cli_channel, sender_id="user", chat_id=cli_chat_id, content="/stop"))` |
| `_on_escape()` | 297–302 | `asyncio.run_coroutine_threadsafe(_publish_stop_command(), _interactive_loop)` + done-callback that surfaces exceptions |
| `_on_ctrl_c()` | 304–309 | sets `shutdown_requested`, `turn_done`, `agent_loop.stop()`, `monitor_stop` |
| Monitor start | 407–413 | `monitor_stop.clear()` → `_monitor_thread = watch_control_keys(on_escape=..., on_ctrl_c=..., stop_event=monitor_stop)` |
| Wait / stop | 415–420 | `await turn_done.wait()` → `monitor_stop.set()` → `_monitor_thread.join(timeout=2)` |
| Shutdown check | 422–423 | `if shutdown_requested.is_set(): break` |
| Teardown | 454–459 | `finally:` → `monitor_stop.set()` + `agent_loop.stop()` + task cleanup |

**Escape reuses the existing `/stop` path** — no new cancellation primitive. The
`/stop` InboundMessage triggers `loop._cancel_active_tasks(ctx.key)` exactly as
if the user had typed it.

### 3.4 Merge risk

- **Low** for `input_monitor.py` (new, self-contained, stdlib-only).
- **Medium** for `cli/agent.py`: upstream is actively refactoring the CLI
  (this feature was already re-applied once after the
  `commands.py` → `agent.py` split in upstream commit `e2563e2e`).

### 3.5 Conflict-resolution playbook

1. Keep `input_monitor.py` verbatim — it never conflicts with upstream.
2. In `run_interactive()` ensure the **three events** exist:
   `shutdown_requested`, `monitor_stop`, `turn_done`.
3. Wrap the `await turn_done.wait()` call with the monitor
   start/stop/join block (lines 407–420) — this is the block upstream churn
   most likely to displace. The monitor must start **after** the inbound
   message is published and **before** the wait; it must stop **after** the
   wait resolves.
4. Keep `_on_escape` / `_on_ctrl_c` definitions and the
   `monitor_stop.set()` in the `finally` block.
5. If upstream moves the channel/chat_id derivation, `_publish_stop_command`
   must keep using `cli_channel` / `cli_chat_id` (split from `session_id`
   at lines 255–258).

---

## Feature 4: Tool-Call Performance (per-tool disk latency)

**Status:**
- **Feature 4a (tool-results offload / fast local dir):** Active, survives the
  upstream SQLite migration. Confirmed working in `ys-nanobot/improvements`
  (2026-10-19 merge).
- **Feature 4b (runtime-checkpoint sidecar):** **Retired** by upstream commit
  `8f6a5594f` (SQLite migration). The JSONL `JsonlSessionStore` and its
  `save_runtime_checkpoint_snapshot` API no longer exist. `_runtime_checkpoint_cache_dir()`
  is kept as a no-op helper for back-compat with imports. See §4.6.

### 4.1 Motivation & design

When the agent workspace (or the config dir holding sessions) sits on a slow
mount (e.g. a network/HDD drive), **every tool call** pays fixed disk costs
that stall the event loop for tens to hundreds of ms:

1. **Tool-result offload writes** — any result > `max_tool_result_chars`
   (default 16,000) is written to `{workspace}/.nanobot/tool-results/` via
   `_write_text_atomic()`, which does **file fsync + directory fsync**.
   Measured on a slow mount: **~46–54 ms per write** (vs 0.04 ms on `/tmp`).
2. **Runtime-checkpoint sidecars** — the runner emits **two checkpoints per
   tool batch** (`awaiting_tools` + `tools_completed`), each synchronously
   serializing the whole transcript state and writing it next to the session
   file **on the event loop** (grows quadratically with transcript size).

Three fixes, all behavior-preserving for normal (fast-disk) setups:

1. **No-fsync offload writes** — regenerable cache files skip fsync.
2. **Fast local dirs** — tool-results and runtime-checkpoint sidecars can be
   redirected to `~/.cache/nanobot/...` (config knob + automatic default).
3. **Coalesced, off-loop checkpoint writes** — checkpoints are captured
   synchronously but written via `asyncio.to_thread` with per-session
   coalescing (identical payloads skipped), so the event loop never blocks.

### 4.2 Exact code contracts

**`nanobot/utils/helpers.py`:**

```python
def _write_text_atomic(path: Path, content: str, *, fsync: bool = True) -> None:
    # fsync=False skips file + directory fsync (regenerable caches only)

def maybe_persist_tool_result(
    workspace: Path | None,
    session_key: str | None,
    tool_call_id: str,
    content: Any,
    *,
    max_chars: int,
    results_dir: Path | None = None,   # NEW: overrides {workspace}/.nanobot/tool-results
) -> Any
```

**`nanobot/config/schema.py` — `AgentDefaults`:**

```python
tool_results_dir: str | None = Field(
    default=None,
    validation_alias=AliasChoices("toolResultsDir", "tool_results_dir"),
    serialization_alias="toolResultsDir",
)  # None = workspace default; relative paths resolve against the workspace
```

**`nanobot/agent/context_governance.py` / `nanobot/agent/runner.py`:**

- `ContextGovernanceConfig.tool_results_dir: Path | None = None` — passed to
  `maybe_persist_tool_result(results_dir=...)`.
- `AgentRunSpec.tool_results_dir: Path | None = None` — threaded into
  `ContextGovernanceConfig` in `AgentRunner.run()`.

**`nanobot/agent/loop.py`:**

```python
def _runtime_checkpoint_cache_dir() -> Path | None:
    # ~/.cache/nanobot/runtime-checkpoints (falls back to /tmp, then None)
    # passed as SessionManager(checkpoint_dir=...) in create_loop()

def _schedule_checkpoint_write(self, session: Session) -> None:
    # Called from _set_runtime_checkpoint(). Captures (payload, provider_state)
    # synchronously, coalesces per-session by token, then:
    #   loop.create_task(asyncio.to_thread(_write))
    # where _write() calls sessions.save_runtime_checkpoint_snapshot(...)
```

**`nanobot/session/manager.py`:**

```python
class JsonlSessionStore:
    def __init__(self, workspace, *, sessions_root=None, checkpoint_dir=None):
        ...
        self._checkpoint_dir = ...  # None → checkpoints next to session files
    def get_runtime_checkpoint_path(self, key):  # uses _checkpoint_dir if set
    def save_runtime_checkpoint_snapshot(self, session, *, payload, provider_state):
        # writes a captured snapshot without reading the mutated session
    def _write_checkpoint_unlocked(self, session, *, checkpoint, provider_state):
        # shared write helper (caller holds _session_files_lock)

class SessionManager:
    def __init__(self, workspace, *, store=None, sessions_root=None, checkpoint_dir=None):
    def save_runtime_checkpoint_snapshot(self, session, *, payload, provider_state):
        # facade: policy.persist check → _jsonl_store delegation → _remember()
```

### 4.3 Integration points (only places conflicts can occur)

| File | Location | What conflicts |
|------|----------|----------------|
| `nanobot/utils/helpers.py` | `_write_text_atomic`, `maybe_persist_tool_result` | Upstream changes to atomic-write or offload signatures |
| `nanobot/config/schema.py` | `AgentDefaults` | Upstream adds new default fields |
| `nanobot/agent/context_governance.py` | `ContextGovernanceConfig` | Upstream dataclass churn |
| `nanobot/agent/runner.py` | `AgentRunSpec` + `run()` | Upstream spec/runner refactors |
| `nanobot/agent/loop.py` | `_set_runtime_checkpoint`, `create_loop()` SessionManager construction | **Hot zone** — upstream checkpoint/recovery refactors |
| `nanobot/session/manager.py` | `JsonlSessionStore.__init__`, `SessionManager.__init__`, checkpoint writers | Upstream session-store churn |

### 4.4 Merge risk

- **Medium–High** for `loop.py` and `session/manager.py`: upstream is actively
  refactoring checkpoint/recovery plumbing (this feature was authored right
  after the "make run usage explicit" refactor that removed `loop._last_usage`).
- **Low** for the rest: the schema field, dataclass fields, and `fsync` kwarg
  are purely additive.

### 4.5 Conflict-resolution playbook

1. **`_write_text_atomic`**: if upstream rewrote it, re-add the
   `fsync: bool = True` keyword and the two `fsync=False` calls inside
   `maybe_persist_tool_result`. If `maybe_persist_tool_result` changed, keep
   the `results_dir` kwarg and
   `ensure_dir(results_dir if results_dir is not None else workspace / _TOOL_RESULTS_DIR)`.
2. **Dataclass plumbing**: keep `tool_results_dir` on `AgentRunSpec` **and**
   `ContextGovernanceConfig`, plus the two pass-throughs (`AgentRunSpec →
   ContextGovernanceConfig` in `run()`; `ContextGovernanceConfig →
   maybe_persist_tool_result` in `normalize_tool_result()`).
3. **`_schedule_checkpoint_write`** is the block upstream churn most likely to
   displace. If `_set_runtime_checkpoint` changed, re-add the coalescing writer
   verbatim (capture → token → `asyncio.to_thread` → snapshot write).
4. **Session store**: keep `checkpoint_dir` on both `JsonlSessionStore` and
   `SessionManager.__init__`, and the `_checkpoint_dir` branch in
   `get_runtime_checkpoint_path()`. Keep `save_runtime_checkpoint_snapshot` on
   both classes (`_write_checkpoint_unlocked` is the shared writer).
5. Verify with the checklist in §6 (commands) and the merge guard:

```
Search for _schedule_checkpoint_write in nanobot/agent/loop.py and
save_runtime_checkpoint_snapshot in nanobot/session/manager.py.
If missing → re-add both (the coalescing writer + the snapshot facade).
Also confirm _runtime_checkpoint_cache_dir() is used in create_loop().
```

### 4.6 Retirement of Feature 4b (post-2026-10-19 merge)

Upstream commit `8f6a5594f` ("refactor(session): centralize state ownership in
SQLite") replaced the JSONL-based `JsonlSessionStore` with a new
`SqliteSessionStore`. The change **eliminated the entire runtime-checkpoint
sidecar mechanism** that Feature 4b was built around:

| Concept | Pre-SQLite | Post-SQLite |
|---|---|---|
| Persistence backend | `JsonlSessionStore` (JSONL files + sidecar checkpoints) | `SqliteSessionStore` (single SQLite DB + WAL) |
| Per-tool disk write | 2 fsync'd JSONL checkpoints per tool batch | One DB transaction at turn end |
| Checkpoint sidecar API | `save_runtime_checkpoint_snapshot` (Feature 4b target) | `await sessions.state.checkpoint_view()` (async, no fsync) |
| In-flight coalescing | Required (Feature 4b) | Not needed (SQLite writes are batched) |

**Removed symbols** (Feature 4b implementation):
- `nanobot/session/manager.py`: `JsonlSessionStore` (whole class),
  `_SessionFileSnapshot`, `SessionRestoreResult`, `SessionStore(Protocol)`,
  `save_runtime_checkpoint_snapshot`, `_write_checkpoint_unlocked`,
  `_session_files_lock` (lock only — the SQLite store has its own)
- `nanobot/agent/loop.py`: `_schedule_checkpoint_write`

**Preserved symbols** (kept as no-ops for back-compat):
- `_runtime_checkpoint_cache_dir()` — returns `None`. SQLite doesn't need it.

**Survivors** (Feature 4a, still active):
- `_write_text_atomic(..., fsync=False)` and `maybe_persist_tool_result(..., results_dir=...)`
  in `nanobot/utils/helpers.py`
- `toolResultsDir` config in `nanobot/config/schema.py`
- `ContextGovernanceConfig.tool_results_dir`, `AgentRunSpec.tool_results_dir`

If you ever wonder "where did Feature 4b go?" — it was retired by upstream's
SQLite migration, not by a YS-Nanobot decision. The motivation (avoid disk
stalls on slow mounts) is partially addressed by SQLite's transactional WAL
already; the *remaining* concern (oversized tool-result offload on slow
mounts) is still handled by Feature 4a.

---

## Feature 5: Prompt Launcher — `/prompt <name>` + `/prompt-list`

**Status:** New on `ys-nanobot/improvements` (not yet upstream).

### 5.1 Motivation & design

The agent workspace may hold reusable prompt snippets under
`{workspace}/prompts/` (the same folder that hosts `dream.md` and
`evaluator.md` overrides). This feature lets a user launch any of them as a
full agent turn:

- `/prompt <name> [extra text...]` loads `{workspace}/prompts/<name>.md` and
  replaces the inbound message content with the prompt body, appending any
  trailing user text. The command handler returns `None`, so the turn proceeds
  through the normal agent pipeline (`_build_turn` → `_run_turn`) exactly like
  `/goal` does.
- `/prompt-list` lists every non-empty `.md` file under `prompts/` that is not
  an internal override (`dream`, `evaluator`) and not inside the
  `system_prompts/` subdirectory (used by Feature 1).

The loaded prompt body is what flows to the LLM **and** what gets persisted as
history (matching `/goal`'s behavior), not the raw `/prompt ...` text.

### 5.2 Exact code contracts

**`nanobot/command/prompt_cmds.py` (new, ~180 lines):**

```python
async def cmd_prompt(ctx: CommandContext) -> OutboundMessage | None:
    """``/prompt <name> [extra text...]`` — launch a saved prompt as an agent turn."""
    # - resolves workspace via ctx.loop.workspace (falls back to ctx.loop.context.workspace)
    # - loads prompts/<name>.md via load_workspace_prompt_override()
    # - rejects names containing '/' or '\\' (path traversal guard)
    # - sets ctx.msg.metadata['prompt_launched'] = name
    # - sets ctx.msg.content = prompt_body (+ '\n\n' + extra if provided)
    # - returns None → normal agent turn proceeds with the loaded prompt

async def cmd_prompt_list(ctx: CommandContext) -> OutboundMessage:
    """``/prompt-list`` — list all launchable prompts under prompts/."""
    # - skips empty files, internal overrides (dream/evaluator), system_prompts/
    # - one line per prompt: `name` (N chars) — first line preview

_NON_LAUNCHABLE_PROMPTS = {"dream", "evaluator"}
_NON_LAUNCHABLE_SUBDIRS = {"system_prompts"}
```

**`nanobot/command/builtin.py` — registration & specs:**

```python
# In BUILTIN_COMMAND_SPECS (before the /pack specs):
BuiltinCommandSpec(
    "/prompt", "Launch prompt",
    "Launch a saved prompt from prompts/<name>.md as an agent turn.",
    "sparkles", "<name> [extra text...]",
    lifecycle="agent_turn_with_args", accepts_args=True,
),
BuiltinCommandSpec(
    "/prompt-list", "List prompts",
    "List all launchable prompts under the workspace prompts folder.",
    "list",
),

# In register_builtin_commands() (right before the pack block):
from nanobot.command.prompt_cmds import cmd_prompt, cmd_prompt_list
router.prefix("/prompt ", cmd_prompt)
router.exact("/prompt", cmd_prompt)
router.exact("/prompt-list", cmd_prompt_list)
```

`lifecycle="agent_turn_with_args"` makes WebUI treat `/prompt <name>` as a
normal agent turn (same as `/goal`), while bare `/prompt` stays side-channel.

### 5.3 Integration points (only places conflicts can occur)

| File | Location | What conflicts |
|------|----------|----------------|
| `nanobot/command/builtin.py` | `BUILTIN_COMMAND_SPECS` + `register_builtin_commands()` | Upstream command additions/churn |
| `nanobot/utils/workspace_prompts.py` | `load_workspace_prompt_override` signature | Upstream changes to prompt-override loading |
| `nanobot/command/router.py` | none (pure consumer) | — |

### 5.4 Merge risk

- **Low.** New self-contained module; only two touch points in `builtin.py`.
- The `prompt_cmds.py` module never conflicts with upstream (no counterpart).

### 5.5 Conflict-resolution playbook

1. If `register_builtin_commands()` changed, re-add the three router lines
   (`/prompt ` prefix, `/prompt` exact, `/prompt-list` exact) — keep them right
   before the session-pack block.
2. If `BUILTIN_COMMAND_SPECS` churned, re-add the two specs verbatim.
3. If `load_workspace_prompt_override` signature changed, adapt the call in
   `cmd_prompt`/`cmd_prompt_list`.
4. Verify with the checklist in §6:

```
Search for cmd_prompt in nanobot/command/prompt_cmds.py and
nanobot/command/builtin.py. If missing → re-add the module and both specs.
```

---

## Feature 6: Async-Fire-and-Forget Session Save

> **⚠️ Retired by upstream (2026-10-19).** The SQLite migration
> (`8f6a5594f`) replaced `self.sessions.save(session)` with
> `await self.sessions.state.finish_turn(session)` (which already runs the
> DB transaction off the event-loop thread). The motivation (hide disk-flush
> latency from the user) is now satisfied by upstream's new path. The
> `schedule_session_save` and `await_pending_session_saves` helpers were
> removed, along with `tests/agent/test_async_save.py`. See §6.6 below for
> the full rationale.

### What it does

The trailing `sessions.save(session)` at the end of every turn is scheduled
as a background task instead of awaited inline. The user sees the assistant
response the moment `_persist_turn` finishes; the JSON flush completes a few
milliseconds later on the event loop. Durability is preserved by:

1. `aclose()` already awaits `_background_tasks` on shutdown.
2. The existing `SessionManager._session_files_lock` (atomic-rename) still
   serializes concurrent disk writes.
3. A new `await_pending_session_saves()` helper is available for tests and
   callers that need a strong durability boundary before reading the session
   back from disk.

### Why this matters

Per-turn latency is dominated by the LLM stream, but the trailing disk write
can still be tens of milliseconds on slow mounts (NFS, network drives, USB).
With sync saves the user pays that latency on every turn before the response
appears. With async saves the response appears immediately and the disk write
is hidden behind the user's reaction time.

Measured on a synthetic workload with a 30 ms artificial write latency:

| | Total | Per-turn |
|---|---|---|
| Sync save | 6145.8 ms | 122.92 ms |
| Async save | 3931.9 ms | 78.64 ms |
| **Win** | **2213.9 ms** | **44.28 ms (1.6x)** |

### Where it lives

| File | Change |
|---|---|
| `nanobot/agent/loop.py:1636` | New `schedule_session_save(session)` helper |
| `nanobot/agent/loop.py:1662` | New `await_pending_session_saves()` helper |
| `nanobot/agent/loop.py:2142` | `_persist_turn` calls `schedule_session_save` instead of `self.sessions.save` |
| `tests/agent/test_async_save.py` | 5 new tests covering the contract |

### Recovery path is intentionally sync

The cancellation handler in `AgentLoop.run()` (the `/stop` flow) still calls
`self.sessions.save(session)` synchronously. A `/stop` must materialize
partial context immediately so the next prompt sees completed tool results;
deferring that save would lose state on a fast subsequent shutdown. The
async-save path applies only to the normal `_persist_turn` flow.

### Merge playbook

Upstream may touch `loop.py` to refactor `_persist_turn`. When resolving:

1. If upstream removed the trailing `sessions.save(session)` entirely, **add
   it back via `self.schedule_session_save(session)`**, not via direct call.
2. If upstream added a new stage before `_persist_turn` that also calls
   `self.sessions.save(session)`, leave it alone if it's in the
   `_build_turn` / early-restore path (those run before the user has a
   response to see, so a sync save is fine), but **convert any save at the
   end of `_run_turn` or `_prepare_outbound` to `schedule_session_save`**.

### 6.6 Retirement rationale (2026-10-19 merge)

Feature 6 targeted `self.sessions.save(session)` on the legacy JSONL-backed
`SessionManager`. Upstream's SQLite refactor replaced this with:

```python
await self.sessions.state.finish_turn(session)
```

in `_persist_turn`. The new path is **already structured for off-loop disk
work**: `SessionState.finish_turn` → `_submit_draft` → `_execute` → a
single transaction against the SQLite store. The motivation of Feature 6
(hide the disk-flush latency from the user) is now satisfied by upstream's
design.

Re-implementing Feature 6 against SQLite would require:
- Deferring the entire `_execute` call (not just a JSON flush), AND
- Coordinating with `SessionState`'s per-key locking, AND
- Rebuilding `await_pending_session_saves` against `_execute`'s coroutine
  chain

For negligible benefit (SQLite transactions are already fast — a typical
turn write is sub-ms on a slow mount), the feature was retired. The
recovery path (the `/stop` cancellation handler) still synchronously
materializes partial context, so durability semantics are preserved.

**Removed:**
- `AgentLoop.schedule_session_save()` — background save scheduling
- `tests/agent/test_async_save.py` — 5 contract tests

**No-op shim retained for upstream tests (added post-cleanup):**
- `AgentLoop.await_pending_session_saves()` — kept as `async def …: return None`
  on `AgentLoop`. The upstream regression suite at
  `tests/agent/test_loop_save_turn.py` (5 tests: Xubin Ren / yeyitech /
  xzq.xu / tangtaizhong666, April–August 2026) and
  `tests/command/test_compact_command.py` (chengyongru, 2026-09-17) call
  `loop.await_pending_session_saves()` between triggering a turn and
  asserting on the persisted session. Their assertion logic is
  independent of the drain; the method just returns instantly. Removing
  the calls would cost us free upstream regression coverage on every
  future cycle, so the symbol stays. See `nanobot/agent/loop.py` (just
  after `_persist_turn`); same precedent as `_runtime_checkpoint_cache_dir`
  in §4.6.

**Behavior preserved:** `_persist_turn` awaits
`self.sessions.state.finish_turn(session)` directly. Cancellation handlers
in `AgentLoop.run()` continue to call the synchronous materialization path
where they need to.

If a future upstream change reintroduces a slow per-turn write path
(e.g. a separate compaction flush), Feature 6 could be reborn with the
same motivation but targeting `_execute` instead of `sessions.save`.

### 6.7 No-op compatibility shim — FINALLY RETIRED (cycle #22, 2026-12-07)

During the cycle #17 repair pass we discovered that the cleanup commit had
left seven upstream-authored tests calling the removed helper. Deleting
them would have bought us nothing and lost us free regression coverage for
next cycle's merge. The chosen fix follows the existing precedent for
`_runtime_checkpoint_cache_dir()` (§4.6): re-export the symbol as a
no-op async method on `AgentLoop`. `await self.sessions.state.finish_turn()`
in the current SQLite-backed `_persist_turn` is already synchronous, so
there is no save queue to drain — `await_pending_session_saves()` simply
returns.

**Cycle #22:** upstream itself removed the last callers — the v0.5.0-era
rewrites of `tests/agent/test_loop_save_turn.py` and
`tests/command/test_compact_command.py` no longer reference the helper.
Per the playbook note below, the shim was dropped and upstream's test
renames now carry the regression suite. `AgentLoop.await_pending_session_saves`
is gone; Feature 6 is fully closed.

**Merge playbook update:** if upstream ever deletes the symbol itself
(e.g. renames the test boundary helper to something else), update the
shim to delegate to the new name, or drop the shim and let upstream's
test renames carry the regression suite. Do **not** add real draining
logic; that would re-introduce the fire-and-forget queue Feature 6 was
retired *to remove*.

---

## Feature 7: Session Handler — `/handler <session-id>` (TUI only)

**Status:** New on `ys-nanobot/improvements` (not yet upstream).

### 7.1 Motivation & design

Inside an interactive TUI session the user sometimes wants to *hand off*
control to a named session — for example, "let me continue this thread
under `assistant:qna#01`". The new `/handler` slash command makes that
explicit:

- `/handler <session-id>` switches the current TUI loop's effective
  session to the named one, resuming from its last checkpoint.
- The `<session-id>` argument accepts three equivalent shapes:
  1. **Canonical:** `assistant:qna#01` (channel + name + `#pack` suffix).
  2. **WebUI form:** `websocket:assistant:qna:01` (the `websocket:`
     prefix is stripped and `:` is normalised back to `#` for the pack
     separator — `#` is the URL fragment delimiter on the WebUI side
     and gets rewritten to `:` there).
  3. **Bare:** `qna#01` (resolves against the current channel; uses the
     channel of the active TUI session as the prefix).

The handler does not transfer conversation history between sessions —
the *active* session's running turn continues, and the named session
becomes the one that will receive the next user input. There is no
"absorb" of one session into another.

The handler is **TUI-only**. Invoking it from a non-TUI CLI session
(classic prompt, single-message, gateway) raises a clear error. This
matches `/prompt`'s design: the command only makes sense in an
interactive context.

### 7.2 Argument grammar

```
<session-id>  ::=  [websocket:]<channel>:<name>[\#| :]NN
                |  [websocket:]<channel>:<name>            (no pack)
                |  <name>[\#| :]NN                          (bare, current channel)
                |  <name>                                   (bare, current channel, no pack)
```

- `<channel>` is one of: `assistant`, `any`, `office`, `cli`, `local`,
  `think`, `work`, `life`, `main`, `engineer`, `hr`, `rnd`, `bus`,
  `logger`, `doctor`, `interagent`, `websocket` (treated as a no-op
  prefix, not a real channel). An unknown channel is rejected.
- `<name>` is a string with no colons or `#` characters. Empty name is
  rejected.
- Pack separator `#` is canonical; `:` after a non-empty name is
  accepted as a WebUI-compatible alias and normalised to `#`.

### 7.3 Implementation contract (`nanobot/command/handler_cmds.py`)

```python
async def cmd_handler(ctx: CommandContext) -> OutboundMessage | None:
    """Switch the TUI loop's effective session to the one named by ctx.args."""
    raw = (ctx.args or "").strip()
    if not raw:
        raise CommandError("usage: /handler <session-id>")
    parsed = parse_handler_target(raw, default_channel=ctx.channel)
    # parsed is a HandlerTarget dataclass with channel, name, pack fields
    target_key = parsed.session_key   # canonical: "<channel>:<name>#NN"
    target = ctx.loop.sessions.get_or_create(target_key)
    if ctx.loop._active_session_key == target_key:
        return OutboundMessage(content=f"already on session {target_key}")
    ctx.loop.switch_active_session(target_key)
    return OutboundMessage(content=f"switched to {target_key}")
```

The `parse_handler_target(raw, default_channel)` helper lives in
`nanobot/command/handler_grammar.py` and is the only piece that knows
about the `websocket:` prefix and `#` ↔ `:` normalisation.

### 7.4 Integration points (only places conflicts can occur)

- `nanobot/command/builtin.py`:
  - Add `"/handler"` to `BUILTIN_COMMAND_SPECS` next to `/prompt` and
    `/pack` (around line 186).
  - Register `router.exact("/handler", cmd_handler)` in
    `register_builtin_commands()` (around line 1187).
- `nanobot/agent/loop.py`:
  - New method `AgentLoop.switch_active_session(key: str) -> None` that
    updates the loop's `_active_session_key` and rebinds any per-session
    subsystems. Keep the implementation narrow — do *not* touch the
    `_persist_turn` path or the SQLite store.
- `nanobot/cli/tui_launcher.py`:
  - The `/handler` command is reachable only from inside a TUI loop.
    The CLI entry (`nanobot agent`) does not need changes; the command
    router already dispatches by name.

### 7.5 TUI-only enforcement

`/handler` checks `ctx.session is not None` and `ctx.session.startswith(
"websocket:") or ctx.session_key is not None`. If invoked outside the
TUI, it raises `CommandError("handler only available in TUI sessions")`
with a hint pointing the user at the TUI launcher.

### 7.6 Merge risk

Upstream rarely touches `nanobot/command/builtin.py`'s registration
table — when it does, the new `/handler` registration may collide with
a same-named upstream command. The merge playbook says: **if upstream
adds `/handler` with different semantics, rename ours to `/goto-handler`
or `/resume`** — never silently overwrite the semantics. Update the
doc accordingly.

### 7.7 Verification

- AST parse of `nanobot/command/handler_cmds.py` and
  `nanobot/command/handler_grammar.py`.
- Unit tests in `tests/command/test_handler_commands.py` covering:
  - canonical form (`assistant:qna#01`)
  - WebUI form (`websocket:assistant:qna:01`) → resolves to same key
  - bare form with default channel
  - pack separator normalisation (`:01` ↔ `#01`)
  - reject unknown channel
  - reject empty name
  - reject invocation outside TUI
- Manual smoke from inside an active TUI: `/handler assistant:qna#01`
  should switch sessions without losing the active turn.

### 7.8 CLI session-id normalisation (`nanobot agent -s <session-id>`)

Both the native TUI and the classic-prompt CLI paths consume the same
``-s/--session`` flag. Historically they accepted two distinct naming
schemes for the same logical session:

- ``assistant:qna#01`` — canonical form, used by the TUI and classic CLI.
- ``websocket:assistant:qna:01`` — WebUI-side equivalent. The ``websocket:``
  prefix is the WebUI transport marker; the ``:NN`` pack separator is the
  WebUI's rewrite of the URL-fragment delimiter ``#``.

Sessions stored under both keys coexisted in the same SQLite store with
no link between them, so ``nanobot agent -s websocket:assistant:qna:01``
and ``nanobot agent -s assistant:qna#01`` would silently load two
different sessions.

The hook runs *after* the ``native_tui = message is None and not classic``
decision and is gated on ``not native_tui``, so only the classic-prompt
branch normalises. The native TUI branch keeps the ``websocket:`` form
because upstream's ``_websocket_chat_id`` (called by ``launch_tui``)
requires a ``websocket:``-prefixed key to extract the WebUI chat-id
for routing through the gateway. Without this gate, the TUI branch would
silently load canonical keys and upstream's ``_websocket_chat_id``
would reject them with "the native TUI can open only WebSocket sessions".

Concretely:

- ``nanobot agent -s websocket:assistant:qna:01`` (TUI): the websocket:
  prefix is preserved, ``_websocket_chat_id`` resolves it to the WebUI
  chat-id ``assistant:qna:01``, the TUI loads the same conversation
  thread stored under the canonical ``assistant:qna#01`` key.
- The rule is generic over channel and session name (any ``KNOWN_CHANNELS`
  entry). E.g. ``websocket:engineer:jobs:01`` normalises to
  ``engineer:jobs#01`` on the classic branch and resolves to WebUI chat-id
  ``engineer:jobs:01`` on the native TUI branch — same underlying thread.
  Pinned by ``test_engineer_jobs_resolves_to_same_session``.
- ``nanobot agent -s assistant:qna#01 --no-tui`` (classic): the canonical
  form is preserved, the classic-prompt branch loads the same SQLite
  row.
- ``nanobot agent -s websocket:assistant:qna:01 --no-tui`` (classic): the
  websocket: prefix is stripped, ``:NN`` normalised to ``#NN``, the
  classic branch sees the same canonical key as the previous command.
- ``-s cli:direct`` (the classic-prompt default) is unchanged.
- ``-s`` not given (None) or empty stays as-is.
- Bad input (``-s foo:qna#01``, ``-s assistant:``, ``-s websocket``)
  raises ``typer.BadParameter`` with a clean grammar error, on either
  branch.

Both CLI invocations load the **same conversation thread** because both
read from the same SQLite store; the only difference is the key format
each surface accepts. Sessions that exist *only* under the WebUI form
(no canonical counterpart) remain reachable via ``-s websocket:<key>``;
the classic prompt can be pointed at them too, by passing the same
websocket: form (it will be normalised to canonical on the way in, and
if no canonical row exists, the session is created on first save).

### 7.9 Verification (additions for §7.8)

- AST parse + import-check for the two updated/new files
  (``nanobot/cli/agent.py``, ``tests/cli/test_session_id_normalisation.py``).
- 14 new tests in ``tests/cli/test_session_id_normalisation.py`` covering:
  - canonical / WebUI / classic-default / None / empty inputs
  - bad-input rejection (5 cases)
  - regression test that confirms both CLI invocations from the
    feature request resolve to the same canonical key.
- Manual smoke: ``nanobot agent -s websocket:assistant:qna:01 --classic``
  followed by ``nanobot agent -s assistant:qna#01 --no-tui`` should both
  load the same session and resume from the same checkpoint.

### 7.10 Transport-key session identity (native TUI pack sessions)

§7.8 normalises the *input* to the classic branch, but a native TUI session
*runs and persists* under the transport key ``websocket:<channel>:<name>[:NN]``
with turn-level ``channel="websocket"``. Before this section, the fork
features keyed on the channel saw ``websocket`` for such sessions:

- F1 loaded ``channel_websocket.md`` instead of ``channel_<logical>.md``
  (the file never exists, so no channel prompt at all).
- ``parse_session_key`` raised ``Invalid session key`` for the transport
  form, so /pack status/summary paths did not recognise the session.
- Sidebar titles came only from upstream LLM/WebUI auto-naming.

The contract now (verified by ``tests/session/test_transport_pack_keys.py``):

```
websocket:hr_review:aambience:01  ≡  hr_review:aambience#01
  channel = hr_review   name = aambience   pack = 01
  system prompt file = prompts/system_prompts/channel_hr_review.md
  seeded title       = aambience
```

Implementation points (all fork-owned code paths):

1. ``nanobot/session/pack.py`` — ``_WS_TRANSPORT_RE`` (mirrors
   ``handler_grammar``; ``session/`` must not import ``command/``), plus
   ``normalise_transport_key()``, ``prompt_channel_for_key()``,
   ``title_for_key()``. ``parse_session_key``/``has_pack_index`` fall back
   to the normalised form; two-part keys (``websocket:chat1``) keep their
   old behaviour untouched.
2. ``nanobot/agent/context.py`` — ``build_system_prompt`` /
   ``build_transcript`` / ``build_messages`` accept ``session_key``; the
   F1 prompt lookup prefers ``prompt_channel_for_key(session_key)``.
   The *turn* channel is NOT rewritten: reply-format routing
   (``_get_identity``/``reply_format_for``) still receives ``websocket``.
3. ``nanobot/agent/loop.py`` passes ``active_session_key`` to the turn
   transcript builder; ``_build_compaction_messages`` forwards
   ``session_key``. ``nanobot/agent/memory.py`` (archive replay + token
   probe) passes ``session.key``.
4. ``nanobot/session/manager.py`` — ``Session.__post_init__`` seeds
   ``metadata["title"]`` from ``title_for_key(self.key)`` **only when no
   title is set**. Existing sessions (loaded from SQLite with a title) are
   untouched; the agent can still rename the chat, and non-pack keys
   (``websocket:chat1``, ``cli:direct``) get no seed so upstream
   auto-naming works normally for ordinary chats.
5. ``nanobot/command/handler_grammar.py`` — ``hr_review`` added to
   ``KNOWN_CHANNELS``.
6. ``/status`` pack section — because ``parse_session_key`` normalises
   transport keys, the block renders identically for both forms: Channel
   shows the **logical** channel (``hr_review``, not ``websocket``), plus
   two new lines: ``Prompt: channel_<logical>.md (loaded|missing)`` — the
   F1 file state — and ``Title:`` when the session metadata carries one
   (which §7.10.4 seeds automatically for pack keys). ``/model``'s fork
   channel line likewise prefers ``prompt_channel_for_key`` over the raw
   ``split(":")`` prefix. Verified by
   ``tests/command/test_status_pack_section.py``.

**Merge-risk notes:** point 4 edits ``Session.__post_init__`` in
``manager.py`` (upstream-active file; the fork diff there is small —
resolve by keeping both, the seed block is self-contained). Points 1–3 and
5 touch fork-owned code or fork-added kwargs (default ``None``, so any
upstream call site that doesn't pass ``session_key`` simply keeps the
turn-channel behaviour — fail-soft, never fail-loud).

---

## Feature 8: Skill Launcher — `/skill <name> [instructions...]`

**Status:** New on `ys-nanobot/improvements` (not yet upstream).

### 8.1 Motivation & design

Other agentic frameworks let a user invoke a skill directly as a command.
This fork adds the same to nanobot's slash-command set while leaving the
upstream ``/skill`` listing untouched:

- ``/skill`` (bare) — upstream ``cmd_skill``: lists names + descriptions.
- ``/skill <name> [instructions...]`` — launches the skill **as a normal
  agent turn**. The command resolves ``name`` against the same loader
  ``/skill`` lists (sources in loader order: project ``skills/``,
  workspace ``skills/``, shared, plugin, builtin — the workspace skills
  folder requested here plus everything else discoverable), verifies
  requirements via ``get_skill_availability``, then expands the turn to
  the message ``$<name> [instructions...]``.

The expansion deliberately reuses the existing explicit-invocation path:
``SkillsLoader.build_explicit_skill_runtime_context`` matches
``$skill-name`` references in the *current user message*
(``ContextBuilder.build_current_message`` → ``build_explicit_skill_context``)
and injects the SKILL.md body as an ``[Active Skills]`` runtime-context
block for that turn only. Typing ``/skill weather tomorrow`` is therefore
behaviourally identical to typing ``$weather tomorrow`` manually — no
duplicated loading logic.

### 8.2 Mechanism: `CommandExpansion`, not mutation

The handler returns ``CommandExpansion(message=replace(ctx.msg, content="…",
metadata={original_command, original_content, skill_launched}))`` — the
upstream ``/goal`` mechanism (``nanobot/goal/command.py``). Bookkeeping
(``AgentLoop._prepare_command_expansion``) persists the **original**
``/skill …`` line to session history (``_command=True``), swaps
``ctx.msg`` to the expanded message, and the turn proceeds through the
normal build/run/save stages. ``command_text()`` hides the expansion from
re-dispatch via ``original_command``.

Why not the fork's older ``/prompt`` pattern (mutate ``ctx.msg``, return
``None``)? Because upstream commit ``67742b288`` (2026-10-12, PR #6170)
made ``_dispatch_command`` return ``command_matched=True`` whenever the
raw text was a registered command — so a ``None`` result **ends the turn
with no agent execution**. ``/prompt`` (F5) was silently broken by that
merge (its router-level tests kept passing because they never simulate
the loop stage) and is converted to ``CommandExpansion`` in the same
commit as this feature.

### 8.3 Integration points

| File | Change |
| --- | --- |
| `nanobot/command/skill_cmds.py` | New: `cmd_skill_launch` (fork-owned). |
| `nanobot/command/builtin.py` | `register_core_commands`: `router.prefix("/skill ", cmd_skill_launch)` + a fork-extended spec (`arg_hint`, `lifecycle="agent_turn_with_args"`, `accepts_args=True`) re-registered via `add_spec` (idempotent replacement of the bare-`/skill` spec; `/help` and palette advertise the argument form). Exact `/skill` stays `cmd_skill`. **`CHAT_UI_COMMAND_REPLACEMENTS` emptied** (was `{"/skill": "$"}`): the browser rejection hid `/skill` from WebUI palette/help AND — because the native TUI client also tags messages `webui: true` (`tui/src/client/nanobot-client.ts`) — rejected every `/skill` submit there. The dict itself stays (upstream imports it in `ws_http.py`/`inbound_commands.py`; empty map ⇒ no-op). |
| `nanobot/webui/skills_api.py` | New `skill_command_entries(workspace, disabled_skills=…)`: one `/api/commands`-shaped palette entry (`/skill <name>`, `agent_turn_with_args`, `accepts_args`) per installed, enabled, requirements-met skill (loader order via `installed_only=True` — same set as the `$` menu). |
| `nanobot/webui/ws_http.py` | `_handle_commands` appends those entries after the built-ins (fail-soft: on loader error, built-ins only). This is what the TUI `/`-palette consumes (`fetchSlashCommands` → `CommandMenu.setCommands`); Tab/Enter completion inserts `/skill <name> ` because `accepts_args` is true. No TUI-side changes needed: the lifecycle value is in the client whitelist and the command string is matched by its first token against the registered `/skill` prefix. |
| `tests/webui/test_gateway_webui_smoke.py` | One upstream-pinned assertion inverted (fork-owned change): WebUI `/help` must now *list* `/skill …` rows instead of hiding them. |
| `nanobot/command/prompt_cmds.py` | F5 `/prompt` converted to `CommandExpansion` (bug fix; metadata contract `prompt_launched`/`prompt_truncated` preserved). |

**Channels:** `/skill <name>` works in the native TUI, WebUI, and every
text channel now. WebUI ingress (`inbound_commands.py`) no longer rejects
`/skill` because the replacement map is empty (§8.3).

**Merge risk note:** upstream may re-add keys to
`CHAT_UI_COMMAND_REPLACEMENTS` (it owns the dict and its tests). Before
each merge, `git log -S CHAT_UI_COMMAND_REPLACEMENTS -- nanobot/command/builtin.py`
and re-diff; the smoke-test assertion is the tripwire that catches
upstream re-hiding `/skill`.

### 8.4 Locale / palette

The extended spec reuses the existing `palette.skill.title/description`
keys (present in all 11 languages upstream ships in
`nanobot/command/locales/palette.json`), so
`test_shipped_commands_have_complete_copy` needs no new entries.

### 8.5 Verification

```bash
pytest tests/command/test_skill_launch.py -q      # 7 tests (fork-owned)
pytest tests/command/test_prompt_commands.py -q   # updated for CommandExpansion
pytest tests/webui/test_skills_api.py -q          # +2: palette entry shape/dispatch
pytest tests/webui/test_gateway_webui_smoke.py -q # WebUI /help now lists /skill
pytest tests/command/ -q                          # full command suite green
```

Manual (native TUI, restart the gateway first — stale processes keep old
code):

1. Type `/` at line start → palette now lists every installed skill as
   `/skill <name>` alongside the built-in commands (Tab completes with a
   trailing space so you can type instructions).
2. `/skill` (alone) → listing (unchanged upstream output).
2. `/skill <workspace-skill> do the thing` → the turn runs; the model
   receives the SKILL.md body as `[Active Skills]` plus the instructions;
   history shows your original `/skill …` line, not the expansion.
3. `/skill nonexistent` → ``No skill named …`` text reply.
4. `/prompt <name>` → now actually launches an agent turn (F5 regression
   fix; pre-F8 it replied with the turn ending silently).

---

## 5. Step-by-Step Merge Procedure (from `main`)

Run this exact sequence every time. It is designed so that even a chaotic
upstream merge cannot silently drop a feature.

```bash
# 1. Snapshot & fetch
git status --porcelain          # must be clean; stash if not
git tag "safety/pre-merge-$(date +%Y%m%d-%H%M%S)" HEAD
git fetch origin main           # upstream HKUDS/nanobot

# 2. Pre-merge state check (both directions!)
git rev-list --left-right --count HEAD...origin/main   # expect "N 0" (0 = no new upstream)
git log --oneline HEAD..fork/ys-nanobot/improvements   # expect EMPTY after ff (features present)
git merge-base --is-ancestor origin/main HEAD && echo "main fully merged" || echo "MUST MERGE main"

# 2b. **Architectural-shift scan** — look for upstream refactors that may
#     invalidate a feature's foundation. Cheap heuristic: any commit on
#     origin/main whose diffstat touches more than ~40% of a feature's
#     primary file is suspicious.
git log --oneline --stat origin/main --since="6 months ago" \
  -- nanobot/session/manager.py nanobot/agent/loop.py \
  | head -200
# Inspect the largest diffstats manually. If a refactor changes the
# persistence backend, the public API surface, or the runner's hot loop,
# pause and re-read the affected feature's section before merging.

# 3. If upstream has new commits, merge it
git merge origin/main           # resolve conflicts using the per-feature playbooks above

# 4. Re-apply features if anything was lost (see §6 checklist); then ensure
#    the feature commits are still reachable
git log --oneline HEAD..fork/ys-nanobot/improvements   # should be empty → features intact
```

If the fork branch is ahead of HEAD (features missing locally), fast-forward:

```bash
git merge --ff-only fork/ys-nanobot/improvements
```

**Never** force-push `ys-nanobot/improvements` unless you own the remote copy
(`git push --force-with-lease`, never `--force`). Do **not** rewrite the local
`main` / `origin/main`.

## 6. Quick Conflict Checklist

After any merge/rebase, confirm every row:

| What to check | Where | Why |
|---------------|-------|-----|
| `_load_channel_prompt` method + call site | `nanobot/agent/context.py` | Channel-specific prompts |
| Channel line in `/model` | `nanobot/command/builtin.py` `_model_command_status()` | Channel display |
| `parse_session_key` import | `nanobot/command/builtin.py` (line 17) | Session pack parsing |
| Pack section in `/status` | `nanobot/command/builtin.py` `cmd_status()` (321–362) | Pack display |
| Four `/pack*` registrations | `nanobot/command/builtin.py` `register_builtin_commands()` (1143–1151) | Pack commands |
| `input_monitor.py` | `nanobot/cli/input_monitor.py` | Cancel/interrupt |
| `watch_control_keys` usage + 3 events | `nanobot/cli/agent.py` `run_interactive()` | Cancel/interrupt |
| `session/pack.py` | `nanobot/session/pack.py` | Pack key parsing |
| `session/pack_manager.py` | `nanobot/session/pack_manager.py` | Pack CRUD |
| `command/pack_cmds.py` | `nanobot/command/pack_cmds.py` | Pack commands |
| `session/__init__.py` exports | `nanobot/session/__init__.py` (lines 4–8) | Public API surface |
| `_write_text_atomic` `fsync` kwarg + `results_dir` | `nanobot/utils/helpers.py` | Perf: no-fsync offload (Feature 4a) |
| `toolResultsDir` config | `nanobot/config/schema.py` `AgentDefaults` | Perf: fast local offload dir (Feature 4a) |
| `_schedule_checkpoint_write` | `nanobot/agent/loop.py` | **Retired** (Feature 4b): upstream SQLite migration removed the API |
| `save_runtime_checkpoint_snapshot` + `checkpoint_dir` | `nanobot/session/manager.py` | **Retired** (Feature 4b): `JsonlSessionStore` no longer exists |
| `JsonlSessionStore` class | `nanobot/session/manager.py` | **Retired** (Feature 4b): replaced upstream by `SqliteSessionStore` |
| `prompt_cmds.py` | `nanobot/command/prompt_cmds.py` | Prompt launcher (`/prompt`, `/prompt-list`) |
| Two `/prompt` + `/prompt-list` specs | `nanobot/command/builtin.py` `BUILTIN_COMMAND_SPECS` | Prompt launcher palette/help |
| Three prompt router lines | `nanobot/command/builtin.py` `register_builtin_commands()` (before pack block) | Prompt launcher dispatch |
| `schedule_session_save` + `await_pending_session_saves` | `nanobot/agent/loop.py` | **Retired** (Feature 6): replaced upstream by `await sessions.state.finish_turn()` |
| `self.schedule_session_save(session)` in `_persist_turn` | `nanobot/agent/loop.py` | **Retired** (Feature 6): upstream's new path is already off-loop |
| `test_async_save.py` | `tests/agent/test_async_save.py` | **Retired** (Feature 6): removed with the feature |
| `_runtime_checkpoint_cache_dir()` returns `None` | `nanobot/agent/loop.py` | Feature 4b no-op stub (kept for import back-compat) |

## 7. Post-Merge Verification (commands)

```bash
# AST parse all feature-touched files (fast smoke test)
python3 - <<'EOF'
import ast
files = [
    "nanobot/agent/context.py", "nanobot/cli/agent.py",
    "nanobot/cli/input_monitor.py", "nanobot/command/builtin.py",
    "nanobot/command/pack_cmds.py", "nanobot/session/__init__.py",
    "nanobot/session/pack.py", "nanobot/session/pack_manager.py",
    "nanobot/utils/helpers.py", "nanobot/session/manager.py",
    "nanobot/agent/context_governance.py", "nanobot/agent/runner.py",
    "nanobot/agent/loop.py", "nanobot/config/schema.py",
    "nanobot/command/prompt_cmds.py",
    "nanobot/command/handler_cmds.py",
    "nanobot/command/handler_grammar.py",
]
for f in files:
    ast.parse(open(f).read())
    print(f"OK  {f}")
EOF

# Imports resolve (catches broken relative imports / renamed symbols)
uv run --no-sync python -c \
  "from nanobot.session.pack import SessionPackKey, parse_session_key; \
   from nanobot.session.pack_manager import PackManager; \
   from nanobot.cli.input_monitor import watch_control_keys; \
   from nanobot.agent.context import ContextBuilder; \
   from nanobot.session.manager import SessionManager; \
   from nanobot.utils.helpers import _write_text_atomic, maybe_persist_tool_result; \
   from nanobot.command.prompt_cmds import cmd_prompt, cmd_prompt_list; \
   from nanobot.command.handler_grammar import parse_handler_target, HandlerGrammarError; \
   from nanobot.command.handler_cmds import cmd_handler; print('imports OK')"

# Command tests for the prompt launcher
python3 -m pytest tests/command/test_prompt_commands.py -q

# Full gate (matches CI): lint + strict type check
ruff check nanobot/
uv run --no-sync basedpyright

# Functional smoke (manual): nanobot agent → during a long turn press
# Escape (turn cancels, app stays) and Ctrl+C (clean "Goodbye!" exit).
# Perf sanity: a large tool result (>16k chars) should not stall the loop;
# check that {workspace}/.nanobot/tool-results or the configured
# toolResultsDir receives the offload file with no fsync delay.
```

---

*Maintained as part of the `nanobot-improvements` task
(`user-tasks/nanobot-improvements/USER-TASK.md`). Update this document whenever
a feature's code contracts change — an outdated merge reference is worse than
none.*
