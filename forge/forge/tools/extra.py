"""Secondary tools: HTTP (arbitrary methods), JSON transform, unified diff, archive, SQLite."""
from __future__ import annotations

import difflib
import json
import sqlite3
import tarfile
import zipfile
from pathlib import Path

import httpx

from ..schemas import ActionClass
from .base import Tool, ToolResult
from .filesystem import WorkspaceViolation, _resolve_in_workspace


class HTTPTool(Tool):
    name = "http"
    description = "Make an arbitrary HTTP request (GET/POST/PUT/PATCH/DELETE) with headers/body and return status+body."
    input_schema = {
        "type": "object",
        "properties": {
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
            "url": {"type": "string"},
            "headers": {"type": "object"},
            "json_body": {"type": "object"},
            "timeout_s": {"type": "number"},
        },
        "required": ["method", "url"],
    }
    timeout_s = 20.0

    def classify(self, **kwargs) -> ActionClass:
        method = kwargs.get("method", "GET").upper()
        return ActionClass.READ_ONLY if method == "GET" else ActionClass.EXTERNAL_SIDE_EFFECT

    async def run(self, method: str, url: str, headers: dict | None = None, json_body: dict | None = None, timeout_s: float | None = None) -> ToolResult:
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s) as client:
                resp = await client.request(method.upper(), url, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, error=str(exc))
        try:
            body: object = resp.json()
        except Exception:  # noqa: BLE001
            body = resp.text[:5000]
        return ToolResult(ok=resp.status_code < 400, output={"status": resp.status_code, "body": body}, error="" if resp.status_code < 400 else f"HTTP {resp.status_code}")


class JSONTool(Tool):
    name = "json_transform"
    description = "Parse, query (dot-path), or pretty-print JSON text."
    input_schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}, "path": {"type": "string", "description": "dot path, e.g. a.b.0.c"}},
        "required": ["text"],
    }
    default_action_class = ActionClass.READ_ONLY

    async def run(self, text: str, path: str = "") -> ToolResult:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return ToolResult(ok=False, error=f"invalid JSON: {exc}")
        if path:
            cur = data
            for part in path.split("."):
                try:
                    cur = cur[int(part)] if isinstance(cur, list) else cur[part]
                except (KeyError, IndexError, ValueError, TypeError) as exc:
                    return ToolResult(ok=False, error=f"path {path!r} not found: {exc}")
            data = cur
        return ToolResult(ok=True, output=data)


class DiffTool(Tool):
    name = "diff"
    description = "Produce a unified diff between two text blobs."
    input_schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}, "a_label": {"type": "string"}, "b_label": {"type": "string"}},
        "required": ["a", "b"],
    }
    default_action_class = ActionClass.READ_ONLY

    async def run(self, a: str, b: str, a_label: str = "a", b_label: str = "b") -> ToolResult:
        diff = "\n".join(
            difflib.unified_diff(a.splitlines(), b.splitlines(), fromfile=a_label, tofile=b_label, lineterm="")
        )
        return ToolResult(ok=True, output=diff)


class ArchiveTool(Tool):
    name = "archive"
    description = "Create or extract a .zip/.tar.gz archive within the workspace."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["create", "extract"]},
            "archive_path": {"type": "string"},
            "target_path": {"type": "string", "description": "For create: file/dir to archive. For extract: destination dir."},
        },
        "required": ["action", "archive_path", "target_path"],
    }
    default_action_class = ActionClass.MUTATING

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    async def run(self, action: str, archive_path: str, target_path: str) -> ToolResult:
        try:
            archive = _resolve_in_workspace(self.workspace_dir, archive_path)
            target = _resolve_in_workspace(self.workspace_dir, target_path)
        except WorkspaceViolation as exc:
            return ToolResult(ok=False, error=str(exc))

        if action == "create":
            archive.parent.mkdir(parents=True, exist_ok=True)
            if archive.suffix == ".zip":
                with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                    if target.is_dir():
                        for f in target.rglob("*"):
                            if f.is_file():
                                zf.write(f, f.relative_to(target.parent))
                    else:
                        zf.write(target, target.name)
            else:
                with tarfile.open(archive, "w:gz") as tf:
                    tf.add(target, arcname=target.name)
            return ToolResult(ok=True, output={"created": str(archive)})

        if action == "extract":
            target.mkdir(parents=True, exist_ok=True)
            if not archive.exists():
                return ToolResult(ok=False, error=f"archive not found: {archive_path}")
            if archive.suffix == ".zip":
                with zipfile.ZipFile(archive) as zf:
                    zf.extractall(target)
            else:
                with tarfile.open(archive) as tf:
                    tf.extractall(target)
            return ToolResult(ok=True, output={"extracted_to": str(target)})

        return ToolResult(ok=False, error=f"unknown action: {action}")


class SQLiteTool(Tool):
    name = "sqlite"
    description = "Run a SQL statement against a SQLite database file within the workspace and return rows."
    input_schema = {
        "type": "object",
        "properties": {"db_path": {"type": "string"}, "sql": {"type": "string"}, "params": {"type": "array"}},
        "required": ["db_path", "sql"],
    }
    default_action_class = ActionClass.READ_ONLY

    def __init__(self, workspace_dir: str = "."):
        self.workspace_dir = workspace_dir

    def classify(self, **kwargs) -> ActionClass:
        sql = kwargs.get("sql", "").strip().lower()
        if sql.startswith(("drop", "delete", "truncate")):
            return ActionClass.DESTRUCTIVE
        if sql.startswith(("insert", "update", "create", "alter")):
            return ActionClass.MUTATING
        return ActionClass.READ_ONLY

    async def run(self, db_path: str, sql: str, params: list | None = None) -> ToolResult:
        try:
            target = _resolve_in_workspace(self.workspace_dir, db_path)
        except WorkspaceViolation as exc:
            return ToolResult(ok=False, error=str(exc))
        conn = sqlite3.connect(str(target))
        try:
            cur = conn.execute(sql, params or [])
            if sql.strip().lower().startswith("select"):
                cols = [d[0] for d in cur.description] if cur.description else []
                rows = [dict(zip(cols, row)) for row in cur.fetchall()]
                return ToolResult(ok=True, output=rows)
            conn.commit()
            return ToolResult(ok=True, output={"rows_affected": cur.rowcount})
        except sqlite3.Error as exc:
            return ToolResult(ok=False, error=str(exc))
        finally:
            conn.close()
