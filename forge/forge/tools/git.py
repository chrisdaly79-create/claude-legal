"""Git operations, routed through the same subprocess + classification path as TerminalTool."""
from __future__ import annotations

from ..execution.classifier import classify_command
from ..schemas import ActionClass
from .base import Tool, ToolResult
from .terminal import TerminalTool


class GitTool(Tool):
    name = "git"
    description = "Run a git subcommand (status, diff, log, add, commit, branch, checkout, ...) in the workspace repo."
    input_schema = {
        "type": "object",
        "properties": {
            "args": {"type": "string", "description": "Arguments after 'git', e.g. 'status --short' or 'commit -m \"msg\"'."},
        },
        "required": ["args"],
    }
    default_action_class = ActionClass.READ_ONLY

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir
        self._terminal = TerminalTool(workspace_dir=workspace_dir)

    def classify(self, **kwargs) -> ActionClass:
        action_class, _ = classify_command(f"git {kwargs.get('args', '')}")
        return action_class

    async def run(self, args: str) -> ToolResult:
        return await self._terminal.run(command=f"git {args}")
