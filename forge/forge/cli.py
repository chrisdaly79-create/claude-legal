"""FORGE command-line interface."""
from __future__ import annotations

import asyncio
import logging

import typer
from rich.console import Console
from rich.table import Table

from .capabilities import detect_capabilities
from .config import Settings, get_settings
from .memory.store import MemoryStore
from .orchestrator import Orchestrator, format_response
from .providers import ProviderError, build_provider
from .providers.ollama import OllamaProvider
from .schemas import CapabilityStatus, DepthLevel
from .tools import build_registry

app = typer.Typer(add_completion=False, no_args_is_help=False, help="FORGE — an autonomous problem-solving agent.")
console = Console()


def _configure_logging(settings: Settings, verbose: bool, debug: bool) -> None:
    level = "DEBUG" if debug else ("INFO" if verbose else settings.log_level)
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _build_orchestrator(settings: Settings, *, provider_name: str | None = None, model: str | None = None) -> Orchestrator:
    provider = build_provider(settings, model=model, provider_name=provider_name)
    return Orchestrator(settings, provider)


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context):
    if ctx.invoked_subcommand is None:
        asyncio.run(_repl())


@app.command()
def ask(
    question: str,
    depth: str = typer.Option("standard", help="fast | standard | deep | max"),
    research: bool = typer.Option(None, "--research/--no-research", help="Force research on/off."),
    execute: bool = typer.Option(True, "--execute/--no-execute", help="Actually run tool calls (vs. plan-only)."),
    provider: str = typer.Option(None, help="Override FORGE_PROVIDER for this call."),
    model: str = typer.Option(None, help="Override FORGE_MODEL for this call."),
    verbose: bool = typer.Option(False, "--verbose"),
    debug: bool = typer.Option(False, "--debug"),
):
    """Ask FORGE something. It will deconstruct intent, audit premises, and pick the best route."""
    settings = get_settings()
    _configure_logging(settings, verbose, debug)
    if not execute:
        settings.permission_profile = "OBSERVE"

    try:
        depth_level = DepthLevel(depth.upper())
    except ValueError:
        console.print(f"[red]Unknown depth {depth!r}. Use one of: fast, standard, deep, max.[/red]")
        raise typer.Exit(1)

    orch = _build_orchestrator(settings, provider_name=provider, model=model)
    try:
        response = asyncio.run(orch.run(question, depth=depth_level))
    except ProviderError as exc:
        console.print(f"[red]Provider error:[/red] {exc}")
        raise typer.Exit(1)
    console.print(format_response(response))


@app.command()
def doctor():
    """Report what FORGE can actually do on this machine right now."""
    settings = get_settings()
    registry = asyncio.run(detect_capabilities(settings))

    table = Table(title="FORGE doctor")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail")

    style = {
        CapabilityStatus.READY: "green",
        CapabilityStatus.OPTIONAL: "yellow",
        CapabilityStatus.MISSING: "red",
        CapabilityStatus.ERROR: "red bold",
    }
    for check in registry.checks:
        table.add_row(check.name, f"[{style[check.status]}]{check.status.value}[/{style[check.status]}]", check.detail)
    console.print(table)

    console.print(f"\nProvider: [bold]{settings.provider}[/bold]  Model: [bold]{settings.model}[/bold]")
    console.print(f"Permission profile: [bold]{settings.permission_profile}[/bold]")
    console.print(f"Memory DB: {settings.memory_db}")


@app.command()
def models():
    """List models available from the configured Ollama instance (if any)."""
    settings = get_settings()
    provider = OllamaProvider(model=settings.model, base_url=settings.ollama_base_url)
    names = asyncio.run(provider.list_models())
    if not names:
        console.print(f"[yellow]No models found at {settings.ollama_base_url} (is Ollama running? try `ollama pull llama3.1`)[/yellow]")
        raise typer.Exit(0)
    for n in names:
        marker = " [bold green](current)[/bold green]" if n == settings.model else ""
        console.print(f"- {n}{marker}")


@app.command()
def tools():
    """List every tool FORGE can call, its permission classification, and its input schema."""
    settings = get_settings()
    registry = build_registry(settings)
    table = Table(title="FORGE tools")
    table.add_column("Name")
    table.add_column("Default class")
    table.add_column("Description")
    for tool in registry.all():
        table.add_row(tool.name, tool.default_action_class.value, tool.description)
    console.print(table)


memory_app = typer.Typer(help="Inspect and manage FORGE's persistent memory.")
app.add_typer(memory_app, name="memory")


@memory_app.command("list")
def memory_list(category: str = typer.Option(None, help="Filter by category.")):
    settings = get_settings()
    store = MemoryStore(settings.memory_db)
    items = store.all(category)
    if not items:
        console.print("[yellow]No memories stored yet.[/yellow]")
        return
    table = Table(title=f"Memory ({len(items)} item(s))")
    table.add_column("ID")
    table.add_column("Category")
    table.add_column("Key")
    table.add_column("Value")
    for m in items[:50]:
        table.add_row(str(m.id), m.category, m.key, m.value[:80])
    console.print(table)


@memory_app.command("remember")
def memory_remember(category: str, value: str, key: str = typer.Option("")):
    settings = get_settings()
    store = MemoryStore(settings.memory_db)
    item_id = store.remember(category, value, key=key, provenance="cli")
    console.print(f"[green]Remembered as #{item_id}.[/green]")


@memory_app.command("forget")
def memory_forget(item_id: int):
    settings = get_settings()
    store = MemoryStore(settings.memory_db)
    ok = store.forget(item_id)
    console.print("[green]Forgotten.[/green]" if ok else f"[yellow]No memory with id {item_id}.[/yellow]")


# ── Interactive REPL ─────────────────────────────────────────────────────
_HELP_TEXT = """\
Runtime overrides:
  /brief /deep /research /no-research /execute /plan /verify
  /provider <name>  /model <name>  /tools  /memory  /status  /help  /exit
"""


async def _repl() -> None:
    settings = get_settings()
    _configure_logging(settings, verbose=False, debug=False)
    depth = DepthLevel.STANDARD
    provider_name = settings.provider
    model_name = settings.model
    plan_only = False

    console.print("[bold]FORGE[/bold] — autonomous problem-solving agent. Type /help for commands, /exit to quit.")

    orch = _build_orchestrator(settings, provider_name=provider_name, model=model_name)

    while True:
        try:
            line = console.input("[bold cyan]forge>[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break
        if not line:
            continue

        if line.startswith("/"):
            parts = line.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""

            if cmd in {"/exit", "/quit"}:
                break
            if cmd == "/help":
                console.print(_HELP_TEXT)
            elif cmd == "/brief":
                depth = DepthLevel.FAST
                console.print("[green]depth=FAST[/green]")
            elif cmd == "/deep":
                depth = DepthLevel.DEEP
                console.print("[green]depth=DEEP[/green]")
            elif cmd == "/plan":
                depth = DepthLevel.MAX
                console.print("[green]depth=MAX[/green]")
            elif cmd == "/research":
                console.print("[green]research will be triggered when the pipeline detects a gap[/green]")
            elif cmd == "/no-research":
                console.print("[yellow]research forcing not yet wired to a persistent flag; use `ask --no-research`[/yellow]")
            elif cmd == "/execute":
                plan_only = False
                console.print("[green]execute=on[/green]")
            elif cmd == "/verify":
                console.print("[green]adversarial validation always runs; DEEP/MAX also use an LLM pass[/green]")
            elif cmd == "/provider":
                if arg:
                    provider_name = arg
                    orch = _build_orchestrator(settings, provider_name=provider_name, model=model_name)
                console.print(f"[green]provider={provider_name}[/green]")
            elif cmd == "/model":
                if arg:
                    model_name = arg
                    orch = _build_orchestrator(settings, provider_name=provider_name, model=model_name)
                console.print(f"[green]model={model_name}[/green]")
            elif cmd == "/tools":
                for t in orch.registry.all():
                    console.print(f"- {t.name}: {t.description}")
            elif cmd == "/memory":
                items = orch.memory.all()
                console.print(f"{len(items)} memory item(s) stored.")
            elif cmd == "/status":
                console.print(
                    f"depth={depth.value} provider={provider_name} model={model_name} "
                    f"plan_only={plan_only} permission_profile={settings.permission_profile}"
                )
            else:
                console.print(f"[yellow]Unknown command: {cmd}. Type /help.[/yellow]")
            continue

        try:
            response = await orch.run(line, depth=depth)
        except ProviderError as exc:
            console.print(f"[red]Provider error:[/red] {exc}")
            continue
        console.print(format_response(response))


def app_main() -> None:
    app()


if __name__ == "__main__":
    app_main()
