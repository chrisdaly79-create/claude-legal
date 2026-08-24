"""Persistent Python execution environment.

Keeps a globals() dict alive across calls within a session so multi-step
analysis (load data, transform, validate) doesn't re-pay setup cost each turn.
`exec` runs in a worker thread since it's blocking.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import traceback

from ..schemas import ActionClass
from .base import Tool, ToolResult


class PythonTool(Tool):
    name = "python"
    description = (
        "Execute Python code in a persistent interpreter (state carries over between calls "
        "within this session). Use for calculations, data analysis, file manipulation, "
        "parsing, and hypothesis testing — anything more reliable done exactly than reasoned about."
    )
    input_schema = {
        "type": "object",
        "properties": {"code": {"type": "string", "description": "Python source to execute."}},
        "required": ["code"],
    }
    timeout_s = 30.0
    default_action_class = ActionClass.MUTATING

    def __init__(self):
        self._globals: dict = {"__name__": "__forge_session__"}

    def classify(self, **kwargs) -> ActionClass:
        code = kwargs.get("code", "")
        risky = ("os.remove", "shutil.rmtree", "os.system", "subprocess", "os.unlink")
        if any(tok in code for tok in risky):
            return ActionClass.DESTRUCTIVE if "rmtree" in code or "os.remove" in code else ActionClass.MUTATING
        if any(tok in code for tok in ("open(", "write(")):
            return ActionClass.MUTATING
        return ActionClass.READ_ONLY

    def reset(self) -> None:
        self._globals = {"__name__": "__forge_session__"}

    def _exec_sync(self, code: str) -> tuple[bool, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        ok = True
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                try:
                    compiled = compile(code, "<forge-python-tool>", "eval")
                    result = eval(compiled, self._globals)  # noqa: S307
                    if result is not None:
                        print(repr(result))
                except SyntaxError:
                    exec(compile(code, "<forge-python-tool>", "exec"), self._globals)  # noqa: S102
            except Exception:  # noqa: BLE001
                ok = False
                traceback.print_exc(file=stderr)
        return ok, stdout.getvalue(), stderr.getvalue()

    async def run(self, code: str) -> ToolResult:
        if not code or not code.strip():
            return ToolResult(ok=False, error="empty code")
        loop = asyncio.get_running_loop()
        try:
            ok, out, err = await asyncio.wait_for(
                loop.run_in_executor(None, self._exec_sync, code), timeout=self.timeout_s
            )
        except asyncio.TimeoutError:
            return ToolResult(ok=False, error=f"execution timed out after {self.timeout_s}s")
        return ToolResult(ok=ok, output={"stdout": out, "stderr": err}, error="" if ok else err[-800:])
