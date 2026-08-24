"""System introspection: OS/host facts and process inspection.

Deliberately avoids a psutil dependency — process listing shells out to the
platform's native tool (`ps` / `tasklist`), consistent with "minimize
unnecessary framework dependencies."
"""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
import sys

from ..schemas import ActionClass
from .base import Tool, ToolResult


class SystemInfoTool(Tool):
    name = "system_info"
    description = "Report OS, shell, Python version, and which common developer tools are on PATH."
    input_schema = {"type": "object", "properties": {}}
    default_action_class = ActionClass.READ_ONLY

    async def run(self) -> ToolResult:
        info = {
            "os": platform.system(),
            "os_version": platform.version(),
            "arch": platform.machine(),
            "python_version": sys.version.split()[0],
            "shell": os.environ.get("SHELL", "powershell" if platform.system() == "Windows" else "unknown"),
            "cwd": os.getcwd(),
            "path_tools": {
                tool: shutil.which(tool) is not None
                for tool in ("python3", "git", "node", "npm", "docker", "ollama", "uv", "pip")
            },
        }
        return ToolResult(ok=True, output=info)


class ProcessTool(Tool):
    name = "process"
    description = "List running processes (via `ps aux` / `tasklist`) or check whether a process name is running."
    input_schema = {
        "type": "object",
        "properties": {"filter": {"type": "string", "description": "Optional substring to filter process names/command lines."}},
    }
    default_action_class = ActionClass.READ_ONLY
    timeout_s = 10.0

    async def run(self, filter: str = "") -> ToolResult:  # noqa: A002
        if platform.system() == "Windows":
            args = ["tasklist"]
        else:
            args = ["ps", "aux"]
        try:
            proc = await asyncio.create_subprocess_exec(
                *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self.timeout_s)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=str(exc))
        lines = stdout.decode(errors="replace").splitlines()
        if filter:
            lines = [ln for ln in lines if filter.lower() in ln.lower()]
        return ToolResult(ok=True, output=lines[:200])
