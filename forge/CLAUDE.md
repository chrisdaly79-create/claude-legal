# CLAUDE.md — forge/

This file governs work inside `forge/` specifically. It is a standalone Python application (an
autonomous agent) living as a subdirectory of the `claude-legal` marketplace repo; it has no
relationship to the court-document plugins elsewhere in this repo. Do not import from or reference
`plugins/` here, and do not add legal-domain content to this project.

## What this is

FORGE: an autonomous problem-solving agent that deconstructs user intent, audits premises, breaks
bad frames, generates and scores >=3 solution strategies, executes via a permission-gated tool
layer, and adversarially validates its own result before returning it. See `README.md` for the full
architecture and `forge/schemas.py` for every typed contract passed between pipeline stages.

## Non-negotiable invariants

Changes must never violate these — they are safety properties, not style preferences:

1. **`DESTRUCTIVE` actions are never auto-allowed under any `PermissionProfile`**
   (`forge/execution/permissions.py::_NEVER_AUTO_ALLOWED`). Don't add a code path that bypasses
   `PermissionGate.check` for a tool call.
2. **Every tool call is classified before it runs** (`Executor.call_tool` → `tool.classify()` →
   `PermissionGate.check()` → only then `tool.run()`). Don't call `tool.run()` directly from new code;
   go through `Executor`.
3. **Filesystem tools stay workspace-scoped** (`tools/filesystem.py::_resolve_in_workspace`). A new
   filesystem-touching tool must resolve paths through this helper (or an equivalent workspace
   check), not raw `Path`/`open()`.
4. **External content (tool output, fetched pages, retrieved docs) never goes into the `system` role.**
   It's appended as `user`-role tool-result messages. This is what keeps prompt injection from a
   fetched webpage or a malicious file from redefining FORGE's objective or permissions.
5. **No hard-coded model or provider.** Everything reads from `Settings` (`forge/config.py`) /
   `.env`. If you need a new provider, add an adapter under `forge/providers/` implementing
   `ModelProvider` and register it in `forge/providers/__init__.py::build_provider` — don't special-case
   a vendor SDK call anywhere else in the codebase.
6. **Reasoning stages keep a heuristic fast path.** The pipeline must produce correct, testable
   output with `FORGE_PROVIDER=mock` (no live model) — this is what makes the test suite and CI
   deterministic. If you add LLM-only logic to a reasoning stage, it needs an offline fallback, not
   just a "requires a model" caveat.

## Commands

```bash
./scripts/install.sh                          # one-time setup (creates .venv, copies .env.example)
.venv/bin/python -m pytest -q                  # full test suite (offline, no model server needed)
.venv/bin/forge doctor                         # capability report
.venv/bin/forge ask "..." --depth deep         # ask FORGE something
.venv/bin/python -m py_compile forge/**/*.py   # fast syntax check
```

## Where things live

See `README.md`'s "Directory layout" section — it's the canonical map. In short: `reasoning/` is the
pipeline logic (each stage independently testable), `providers/` is the model backend abstraction,
`tools/` + `execution/` is the tool-calling and safety layer, `orchestrator.py` only sequences the
above under budget/turn limits and contains no reasoning logic itself.

## Adding a new tool

1. Subclass `Tool` in `forge/tools/`, set `name`/`description`/`input_schema`/`default_action_class`.
2. Override `classify()` if risk depends on arguments (see `TerminalTool`, `SQLiteTool` for examples
   of argument-dependent classification).
3. Register it in `forge/tools/__init__.py::build_registry`.
4. Add a test in `tests/test_tools.py`.

## Adding a new reasoning stage or extending an existing one

Keep the heuristic-first shape: a pure function/small class with no provider dependency that handles
the well-known cases deterministically, then an `async` wrapper that optionally calls
`provider.generate_structured(...)` to extend it when a live provider is configured (see
`reasoning/intent.py::analyze_intent` for the pattern). Add prompt text to `forge/prompts/*.md`, not
as an inline string, if it's a primary-stage system prompt (system/intent/critic/validator already
exist as files).
