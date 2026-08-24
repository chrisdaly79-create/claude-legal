import pytest

from forge.tools.filesystem import DirectoryTool, FileReadTool, FileWriteTool, WorkspaceViolation, _resolve_in_workspace
from forge.tools.python_tool import PythonTool
from forge.tools.terminal import TerminalTool


@pytest.mark.asyncio
async def test_file_write_then_read_roundtrip(tmp_path):
    writer = FileWriteTool(workspace_dir=str(tmp_path))
    reader = FileReadTool(workspace_dir=str(tmp_path))
    result = await writer(path="hello.txt", content="hi there")
    assert result.ok
    read_result = await reader(path="hello.txt")
    assert read_result.ok
    assert read_result.output == "hi there"


def test_workspace_violation_blocks_path_traversal(tmp_path):
    with pytest.raises(WorkspaceViolation):
        _resolve_in_workspace(str(tmp_path), "../../etc/passwd")


@pytest.mark.asyncio
async def test_directory_list(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    tool = DirectoryTool(workspace_dir=str(tmp_path))
    result = await tool(path=".", action="list")
    assert result.ok
    assert "a.txt" in result.output


@pytest.mark.asyncio
async def test_python_tool_persistent_state():
    tool = PythonTool()
    r1 = await tool(code="x = 21")
    assert r1.ok
    r2 = await tool(code="x * 2")
    assert r2.ok
    assert "42" in r2.output["stdout"]


@pytest.mark.asyncio
async def test_python_tool_reports_errors_without_crashing():
    tool = PythonTool()
    result = await tool(code="1 / 0")
    assert result.ok is False
    assert "ZeroDivisionError" in (result.error or "")


@pytest.mark.asyncio
async def test_terminal_tool_runs_read_only_command(tmp_path):
    tool = TerminalTool(workspace_dir=str(tmp_path))
    result = await tool(command="echo hello")
    assert result.ok
    assert "hello" in result.output["stdout"]


@pytest.mark.asyncio
async def test_terminal_tool_classifies_before_running():
    tool = TerminalTool()
    assert tool.classify(command="ls").name == "READ_ONLY"
    assert tool.classify(command="rm -rf /tmp/x").name == "DESTRUCTIVE"
