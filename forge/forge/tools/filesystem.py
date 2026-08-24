"""Filesystem tools: read, write, and list — all scoped to the configured workspace."""
from __future__ import annotations

import os
from pathlib import Path

from ..execution.classifier import classify_filesystem_delete, classify_filesystem_write
from ..schemas import ActionClass
from .base import Tool, ToolResult


class WorkspaceViolation(RuntimeError):
    pass


def _resolve_in_workspace(workspace_dir: str, path: str) -> Path:
    base = Path(workspace_dir).resolve()
    target = (base / path).resolve() if not os.path.isabs(path) else Path(path).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise WorkspaceViolation(f"path {path!r} escapes workspace {base}") from exc
    return target


class FileReadTool(Tool):
    name = "file_read"
    description = "Read a UTF-8 text file within the workspace. Returns content, optionally sliced by line range."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        },
        "required": ["path"],
    }
    default_action_class = ActionClass.READ_ONLY

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    async def run(self, path: str, start_line: int | None = None, end_line: int | None = None) -> ToolResult:
        try:
            target = _resolve_in_workspace(self.workspace_dir, path)
        except WorkspaceViolation as exc:
            return ToolResult(ok=False, error=str(exc))
        if not target.exists():
            return ToolResult(ok=False, error=f"not found: {path}")
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except IsADirectoryError:
            return ToolResult(ok=False, error=f"{path} is a directory")
        if start_line or end_line:
            lines = text.splitlines()
            s = (start_line or 1) - 1
            e = end_line or len(lines)
            text = "\n".join(lines[max(s, 0):e])
        return ToolResult(ok=True, output=text)


class FileWriteTool(Tool):
    name = "file_write"
    description = "Write (create or overwrite) a UTF-8 text file within the workspace."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "append": {"type": "boolean", "description": "Append instead of overwrite."},
        },
        "required": ["path", "content"],
    }
    default_action_class = ActionClass.MUTATING

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    def classify(self, **kwargs) -> ActionClass:
        try:
            target = _resolve_in_workspace(self.workspace_dir, kwargs.get("path", ""))
        except WorkspaceViolation:
            return ActionClass.MUTATING
        exists = target.exists()
        return classify_filesystem_write(str(target), overwrite_existing=exists and not kwargs.get("append"))

    async def run(self, path: str, content: str, append: bool = False) -> ToolResult:
        try:
            target = _resolve_in_workspace(self.workspace_dir, path)
        except WorkspaceViolation as exc:
            return ToolResult(ok=False, error=str(exc))
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with open(target, mode, encoding="utf-8") as fh:
            fh.write(content)
        return ToolResult(ok=True, output={"path": str(target), "bytes_written": len(content.encode("utf-8"))})


class DirectoryTool(Tool):
    name = "directory"
    description = "List, create, or recursively delete a directory within the workspace."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "action": {"type": "string", "enum": ["list", "create", "delete"]},
            "recursive": {"type": "boolean"},
        },
        "required": ["path", "action"],
    }
    default_action_class = ActionClass.READ_ONLY

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    def classify(self, **kwargs) -> ActionClass:
        action = kwargs.get("action")
        if action == "create":
            return ActionClass.MUTATING
        if action == "delete":
            return classify_filesystem_delete(kwargs.get("path", ""), recursive=bool(kwargs.get("recursive")))
        return ActionClass.READ_ONLY

    async def run(self, path: str, action: str, recursive: bool = False) -> ToolResult:
        try:
            target = _resolve_in_workspace(self.workspace_dir, path)
        except WorkspaceViolation as exc:
            return ToolResult(ok=False, error=str(exc))

        if action == "list":
            if not target.exists():
                return ToolResult(ok=False, error=f"not found: {path}")
            entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
            return ToolResult(ok=True, output=entries)
        if action == "create":
            target.mkdir(parents=True, exist_ok=True)
            return ToolResult(ok=True, output={"created": str(target)})
        if action == "delete":
            import shutil
            if not target.exists():
                return ToolResult(ok=False, error=f"not found: {path}")
            if recursive:
                shutil.rmtree(target)
            else:
                target.rmdir()
            return ToolResult(ok=True, output={"deleted": str(target)})
        return ToolResult(ok=False, error=f"unknown action: {action}")
