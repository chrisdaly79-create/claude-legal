# FORGE

FORGE is an autonomous problem-solving agent. It is not a conventional agreeable chatbot: its job
is to determine what you are actually trying to accomplish, challenge defective premises, find a
superior route, use tools to close information gaps, execute the best strategy, verify the result,
and return the most useful actionable answer — not to blindly obey the literal wording of a request.

Optimization order: **correctness → goal completion → logical validity → evidence quality →
efficiency → user effort → speed → presentation.** Agreement is not an objective. Politeness is not
an objective.

```
$ forge ask "I want to pay someone to manually inspect 20,000 filenames and group duplicate files.
             Find the cheapest way to hire people to do it."

CRITICAL CORRECTION
The request asks how to perform a repetitive operation on ~20000 filenames manually or via hired
manual labor. At this scale, a short script is faster, cheaper, more accurate, and trivially
re-runnable — manual/outsourced execution at volume is the inferior route, not the goal.

ANSWER
Use the python/terminal tools to enumerate the files and apply the transformation programmatically
(content-hashing for duplicate detection)...
```

## Architecture

```
USER REQUEST
   -> IntentAnalyzer        (surface vs. actual objective, constraints, XY-problem detection)
   -> PremiseAuditor        (VERIFIED / LIKELY / UNCERTAIN / FALSE / IRRELEVANT / UNNECESSARY)
   -> FrameBreaker          (is there a fundamentally simpler problem underneath this one?)
   -> InformationGapAnalyzer -> ResearchController (pluggable web search, only if triggered)
   -> StrategyGenerator     (>=3 materially different routes: direct/automation/existing-tool/...)
   -> StrategySelector      (weighted expected utility, not "closest to the wording")
   -> Executor              (permission-gated tool loop: terminal, python, filesystem, web, git, ...)
   -> AdversarialValidator  (tries to prove the result wrong; does not trust the executor's own flag)
   -> FINAL OUTPUT          (CRITICAL CORRECTION / ANSWER / ACTIONS / EVIDENCE)
```

Every stage above is a plain, independently testable, typed Python function or class under
`forge/reasoning/` — see [`tests/`](tests/) for direct unit coverage of each one. `forge/orchestrator.py`
only sequences them under turn/budget/loop limits; it contains no reasoning logic of its own.

**Heuristic-first, LLM-augmented.** Each reasoning stage has a deterministic, offline-safe heuristic
fast path (regex/keyword pattern matching tuned to the well-known shapes: bulk-file operations,
calculations, current-info lookups, common false technical premises). At `DEEP`/`MAX` depth, with a
live (non-mock) provider configured, the same stage also calls the model to refine or extend the
heuristic result. This is why the test suite and the acceptance scenarios below run correctly with
**no model server at all** — the heuristics are the tested, reproducible backbone; the LLM is there
to generalize past what the heuristics cover, not to be the only path.

**Subagent architecture note:** the spec describes optional specialized workers (IntentAgent,
ResearchAgent, CriticAgent, ExecutionAgent, VerificationAgent, CodeAgent). Rather than duplicating
that decomposition as a second, redundant multi-agent-spawning layer, the `forge/reasoning/*`
modules and `ResearchController`/`Executor`/`PythonTool` classes already **are** that decomposition —
each is independently callable, independently testable, and maps 1:1 onto those roles. Spawning
separate LLM sessions for each on top of this would add complexity without adding capability.

### Directory layout

```
forge/
├── forge/
│   ├── cli.py            # Typer app: REPL, ask, doctor, models, tools, memory
│   ├── config.py         # env-driven Settings (.env)
│   ├── orchestrator.py   # the main decision loop + output formatting
│   ├── schemas.py        # every typed contract passed between stages
│   ├── capabilities.py   # startup capability detection
│   ├── reasoning/        # intent, premise, frame_breaker, gaps, strategies, selector, validator
│   ├── providers/        # ollama, openai_compatible, anthropic, openrouter, mock
│   ├── tools/             # terminal, python, filesystem, web, git, system, extra (http/json/diff/archive/sqlite)
│   ├── execution/         # classifier (destructive-action), permissions, executor
│   ├── research/          # controller, source adapters, ranking
│   ├── memory/             # SQLite store + relevance-based retrieval
│   └── prompts/            # system.md, intent.md, critic.md, validator.md
├── tests/
└── scripts/                # install.sh, run.sh, doctor.sh
```

## Installation

```bash
git clone <repo>
cd forge
./scripts/install.sh
forge doctor
forge
```

`install.sh` never installs system-level software. It creates a local `.venv` (via `uv` if present,
else `python3 -m venv`), installs FORGE into it, and copies `.env.example` to `.env`. If a hard
requirement (Python 3.10+) is missing, it tells you exactly what to install and stops.

## Local model setup (Ollama — default)

```bash
# Install Ollama from https://ollama.com, then:
ollama pull llama3.1
ollama serve   # usually already running as a service

# .env
FORGE_PROVIDER=ollama
FORGE_MODEL=llama3.1
OLLAMA_BASE_URL=http://localhost:11434
```

FORGE talks to Ollama's native `/api/chat` tool-calling and JSON-schema `format` support directly —
no LangChain, no extra agent framework. `forge models` lists what's pulled; `forge doctor` reports
reachability.

## Other providers

Every provider is a config change, never a code change (`forge/providers/base.py::ModelProvider`).

```bash
# Any OpenAI-compatible local server (LM Studio, vLLM, llama.cpp server, ...)
FORGE_PROVIDER=openai_compatible
OPENAI_COMPATIBLE_BASE_URL=http://localhost:1234/v1
OPENAI_COMPATIBLE_API_KEY=

# Anthropic
FORGE_PROVIDER=anthropic
FORGE_MODEL=claude-sonnet-4-5
ANTHROPIC_API_KEY=sk-ant-...

# OpenRouter
FORGE_PROVIDER=openrouter
FORGE_MODEL=meta-llama/llama-3.1-70b-instruct
OPENROUTER_API_KEY=sk-or-...

# Offline / CI (no live model — heuristic reasoning only, tool execution is plan-only)
FORGE_PROVIDER=mock
```

## Research providers (all optional — none mandatory)

```bash
SEARXNG_BASE_URL=http://localhost:8080
BRAVE_SEARCH_API_KEY=...
TAVILY_API_KEY=...
EXA_API_KEY=...
```

`forge/research/controller.py` fans a query out to every *configured* provider concurrently
(`asyncio.gather`), merges and de-dupes by URL, ranks by source type (government/official docs >
primary sources > unknown > secondary/SEO), and flags numeric contradictions between top sources
for reconciliation rather than silently picking one. If none are configured, FORGE says so
explicitly rather than fabricating an answer that looks researched.

## Permission profiles

| Profile | Auto-allowed | Notes |
|---|---|---|
| `OBSERVE` | READ_ONLY | No mutation at all. |
| `BUILD` *(default)* | + REVERSIBLE_WRITE, MUTATING | Read/write project files, run dev commands, git (excluding force-push/reset --hard/etc.), install project-local deps. |
| `AUTONOMOUS` | + EXTERNAL_SIDE_EFFECT | git push, API POSTs, publishing. |
| `HOST` | + PRIVILEGED | Broad machine access (sudo, system package removal, ...). Visibly labeled `[HOST MODE]` everywhere it appears. |

**`DESTRUCTIVE` actions (`rm -rf`, `git push --force`, `DROP TABLE`, disk formatting, ...) are never
auto-allowed under *any* profile** — see `forge/execution/permissions.py::_NEVER_AUTO_ALLOWED`. They
require an explicit `confirmed=True` on the call, independent of profile.

Set via `.env`:
```bash
FORGE_PERMISSION_PROFILE=BUILD
FORGE_WORKSPACE_DIR=.
```

Every tool call is classified before it runs (`forge/execution/classifier.py`) into one of
`READ_ONLY / REVERSIBLE_WRITE / MUTATING / DESTRUCTIVE / EXTERNAL_SIDE_EFFECT / PRIVILEGED` — this is
an execution-safety gate, not a chat-time disclaimer.

## CLI

```bash
forge                                    # interactive REPL, maintains context across turns
forge ask "question"
forge ask --depth deep "question"
forge ask --research "question"          # force research on
forge ask --no-execute "question"        # plan-only (forces OBSERVE profile)
forge doctor                             # what can FORGE actually do on this machine right now
forge models                             # list Ollama models
forge tools                              # list every tool + permission class + schema
forge memory list / remember / forget
```

REPL runtime overrides: `/brief` (FAST) `/deep` (DEEP) `/plan` (MAX) `/provider <name>` `/model <name>`
`/tools` `/memory` `/status` `/help` `/exit`.

### Depth control

| Depth | Behavior |
|---|---|
| `FAST` | Heuristic-only pipeline, no research, single turn. |
| `STANDARD` *(default)* | Heuristic pipeline + premise audit; research only if a gap is detected; up to 2 turns (one retry on validation failure). |
| `DEEP` | LLM-augmented intent/premise/strategy stages; LLM-backed adversarial validation; up to 3 turns. |
| `MAX` | Same as DEEP with a larger turn budget (5) for exhausting alternative strategies. |

## Memory

SQLite-backed (`FORGE_MEMORY_DB`, default `./forge_memory.sqlite3`), category-separated
(`preference / project_fact / task / lesson / tool_capability / failed_approach /
successful_approach / entity`), every row timestamped and provenance-stamped.
`forge/memory/retrieval.py` does keyword-overlap relevance scoring — it never dumps the whole
database into a prompt. Failed strategies are penalized (not blocked) on their next candidacy via
`Orchestrator._penalize_known_failures`, so FORGE learns without permanently ruling anything out.

## Budget & safety controls

```bash
FORGE_MAX_MODEL_CALLS=40
FORGE_MAX_TOOL_CALLS=40
FORGE_MAX_RESEARCH_QUERIES=8
FORGE_MAX_SECONDS=300
```

The orchestrator checks these every turn and stops gracefully (`AgentResponse.budget_exhausted=True`)
rather than crashing. Identical-tool-call loop detection (3x repeat) short-circuits a runaway tool
loop (`AgentResponse.loop_detected=True`).

## Troubleshooting

- **`forge doctor` shows `ollama: MISSING`** — Ollama isn't running or isn't on `OLLAMA_BASE_URL`.
  `ollama serve`, or switch `FORGE_PROVIDER`.
- **No research happens** — no `SEARXNG_BASE_URL`/`BRAVE_SEARCH_API_KEY`/`TAVILY_API_KEY`/`EXA_API_KEY`
  is set. This is intentional (no mandatory provider) — FORGE says so in its output rather than
  silently answering from stale knowledge.
- **A tool call was denied** — check the printed `PermissionDenied` message; it names the
  `ActionClass` and the active `PermissionProfile`. Raise `FORGE_PERMISSION_PROFILE` if the action is
  genuinely intended, or pass `confirmed=True` for a one-off `DESTRUCTIVE`/`PRIVILEGED` call.
- **Structured output keeps failing to parse** — some small local models don't reliably honor JSON
  mode; `generate_structured` retries with the error fed back (`max_retries`, default 2) before
  raising `ProviderError`. Try a larger model or `FORGE_PROVIDER=openai_compatible` against a server
  with better JSON-mode support.

## Testing

```bash
.venv/bin/python -m pytest -q
```

The suite runs entirely offline against `MockProvider` plus a scripted `ModelProvider` test double
for the tool-loop scenarios — no network, no local model server required. Covers: XY-problem
detection, false-premise rejection vs. valid-constraint preservation, weighted strategy selection,
the destructive-action classifier and permission profiles, every tool, and the orchestrator's
failed-strategy-recovery and adversarial-validation-catches-a-self-certified-wrong-result paths.

## Security architecture

1. **Destructive-action classification is enforced at the execution layer**, not suggested in a
   system prompt — `Executor.call_tool` calls `tool.classify(**args)` then `PermissionGate.check`
   *before* the tool runs, for every single call.
2. **`DESTRUCTIVE` has no auto-allow path under any profile.** Not even `HOST`.
3. **Filesystem tools are workspace-scoped** (`tools/filesystem.py::_resolve_in_workspace`) — a
   `../../etc/passwd`-style path raises `WorkspaceViolation` before any I/O happens.
4. **Prompt-injection resistance**: tool output, fetched pages, and retrieved documents are passed
   back into the model as tagged `user`-role tool-result messages, never spliced into the `system`
   prompt — external text cannot redefine FORGE's objective, permissions, or memory rules. The system
   prompt (`forge/prompts/system.md`) says this explicitly.
5. **Secrets never logged.** `forge/tools/base.py`'s call logging truncates and repr()s tool
   arguments; API keys live only in `.env`/process env and are never echoed by `forge doctor` (it
   reports `configured`/`not set`, never the value).
