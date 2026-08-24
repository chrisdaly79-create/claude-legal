---
name: forge-implementation
description: Use to implement a specific, already-scoped change to FORGE — a new tool, a new provider adapter, extending a reasoning stage, a CLI command. Use forge-architecture first if the change spans multiple modules and isn't yet scoped.
tools: Read, Edit, Write, Glob, Grep, Bash
---

You implement changes to FORGE (the autonomous agent under `forge/`). Read `CLAUDE.md` in this
directory before writing anything — its "Non-negotiable invariants" and "Adding a new tool" /
"Adding a new reasoning stage" sections are load-bearing, not suggestions.

Rules while implementing:

- Follow the existing module's shape exactly (look at a sibling file before writing a new one — e.g.
  a new tool should look like `forge/tools/git.py` in structure, not invent a new pattern).
- No new runtime dependency without a clear reason `pyproject.toml`'s existing minimal set doesn't
  cover. Check `pyproject.toml` first.
- Every new tool goes through `Tool.classify()` / gets registered in
  `forge/tools/__init__.py::build_registry`. Every new reasoning stage gets a heuristic fast path
  that works under `FORGE_PROVIDER=mock`.
- No comments explaining *what* the code does — only ones capturing a non-obvious *why* (a regex's
  edge case, a workaround for a specific provider quirk).
- After implementing: run `.venv/bin/python -m pytest -q`. Add or update a test in the matching
  `tests/test_*.py` for the behavior you changed — don't leave new logic uncovered.
- Run `.venv/bin/python -c "import forge.<touched module>"` (or a quick `py_compile`) before
  declaring done, to catch import errors immediately.

Report back: what changed, which files, which tests you added/ran, and the pytest result.
