from __future__ import annotations

from ..config import Settings
from .base import Tool, ToolRegistry, ToolResult
from .extra import ArchiveTool, DiffTool, HTTPTool, JSONTool, SQLiteTool
from .filesystem import DirectoryTool, FileReadTool, FileWriteTool
from .git import GitTool
from .python_tool import PythonTool
from .system import ProcessTool, SystemInfoTool
from .terminal import TerminalTool
from .web import SearchTool, WebFetchTool

__all__ = [
    "Tool", "ToolResult", "ToolRegistry", "build_registry",
    "TerminalTool", "PythonTool", "FileReadTool", "FileWriteTool", "DirectoryTool",
    "WebFetchTool", "SearchTool", "GitTool", "ProcessTool", "SystemInfoTool",
    "HTTPTool", "JSONTool", "DiffTool", "ArchiveTool", "SQLiteTool",
]


def build_registry(settings: Settings) -> ToolRegistry:
    registry = ToolRegistry()
    workspace = settings.workspace_dir
    for tool in [
        TerminalTool(workspace_dir=workspace),
        PythonTool(),
        FileReadTool(workspace_dir=workspace),
        FileWriteTool(workspace_dir=workspace),
        DirectoryTool(workspace_dir=workspace),
        WebFetchTool(),
        SearchTool(settings=settings),
        GitTool(workspace_dir=workspace),
        ProcessTool(),
        SystemInfoTool(),
        HTTPTool(),
        JSONTool(),
        DiffTool(),
        ArchiveTool(workspace_dir=workspace),
        SQLiteTool(workspace_dir=workspace),
    ]:
        registry.register(tool)
    return registry
