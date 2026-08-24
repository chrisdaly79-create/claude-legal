"""Direct terminal execution: bash/zsh on macOS/Linux, PowerShell on Windows."""
from __future__ import annotations

import asyncio
import platform
import shlex

from ..execution.classifier import classify_command
from ..schemas import ActionClass
from .base import Tool, ToolResult


def _shell_invocation(command: str) -> list[str]:
    system = platform.system()
    if system == "Windows":
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    shell = "/bin/bash" if _exists("/bin/bash") else "/bin/sh"
    return [shell, "-lc", command]


def _exists(path: str) -> bool:
    import os
    return os.path.exists(path)


class TerminalTool(Tool):
    name = "terminal"
    description = (
        "Execute a shell command (bash/zsh on macOS/Linux, PowerShell on Windows) in the "
        "configured working directory and return stdout/stderr/exit code."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The shell command to run."},
            "cwd": {"type": "string", "description": "Working directory (default: workspace root)."},
            "timeout_s": {"type": "number", "description": "Timeout in seconds (default 30)."},
        },
        "required": ["command"],
    }
    timeout_s = 30.0
    default_action_class = ActionClass.MUTATING

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    def classify(self, **kwargs) -> ActionClass:
        command = kwargs.get("command", "")
        action_class, _reason = classify_command(command)
        return action_class

    async def run(self, command: str, cwd: str | None = None, timeout_s: float | None = None) -> ToolResult:
        if not command or not command.strip():
            return ToolResult(ok=False, error="empty command")
        work_dir = cwd or self.workspace_dir
        timeout = timeout_s or self.timeout_s
        args = _shell_invocation(command)
        try:
            proc = await asyncio.create_subprocess_exec(
                *args, cwd=work_dir,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return ToolResult(ok=False, error=f"command timed out after {timeout}s: {command!r}")
        except FileNotFoundError as exc:
            return ToolResult(ok=False, error=f"shell not found: {exc}")
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=str(exc))

        out = stdout.decode(errors="replace")
        err = stderr.decode(errors="replace")
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            output={"stdout": out, "stderr": err, "returncode": proc.returncode, "command": command},
            error="" if ok else f"exit code {proc.returncode}: {err[-500:]}",
        )
