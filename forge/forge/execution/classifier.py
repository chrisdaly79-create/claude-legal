"""Destructive-action classifier.

A pure, dependency-free module: given a shell command (or a filesystem
mutation, or an "external side effect" description), decide how dangerous it
is. This is an execution-safety mechanism — it gates what actually runs — not
a chat-time disclaimer generator.
"""
from __future__ import annotations

import re

from ..schemas import ActionClass

# Ordered from most to least dangerous; first match wins.
_DESTRUCTIVE_PATTERNS = [
    r"\brm\s+(-\w*r\w*f|-\w*f\w*r|-rf|-fr)\b",
    r"\brm\s+-rf?\s+/",
    r"\bmkfs\b",
    r"\bdd\s+if=.*of=/dev/",
    r"\bshred\b",
    r"\bgit\s+push\s+.*(--force|-f)\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\s+-\w*[fd]",
    r"\bgit\s+branch\s+-D\b",
    r"\bdrop\s+(table|database|schema)\b",
    r"\btruncate\s+table\b",
    r"\bdel\s+/[sf]\b",
    r"\bremove-item\b.*-recurse",
    r":(){ :\|:& };:",  # fork bomb
]

_PRIVILEGED_PATTERNS = [
    r"^\s*sudo\b",
    r"\bchmod\s+-R\s+777\b",
    r"\bchown\s+-R\b",
    r"\buseradd\b|\buserdel\b|\bpasswd\b",
    r"\bsystemctl\s+(stop|disable|mask)\b",
    r"\bapt(-get)?\s+(remove|purge)\b",
    r"\bbrew\s+uninstall\b",
    r"\breg\s+delete\b",
]

_EXTERNAL_SIDE_EFFECT_PATTERNS = [
    r"\bgit\s+push\b",
    r"\bgh\s+pr\s+(create|merge)\b",
    r"\bgh\s+issue\s+(create|close)\b",
    r"\bcurl\s+.*-X\s*POST\b",
    r"\bnpm\s+publish\b",
    r"\btwine\s+upload\b",
    r"\bdocker\s+push\b",
    r"\bsend(mail|-?message)\b",
]

_MUTATING_PATTERNS = [
    r"\bgit\s+commit\b",
    r"\bgit\s+merge\b",
    r"\bgit\s+rebase\b",
    r"\bgit\s+checkout\b",
    r"\bpip\s+install\b",
    r"\bnpm\s+install\b",
    r"\buv\s+(add|pip\s+install)\b",
    r"\bmv\b",
    r"\bmkdir\b",
    r"\btouch\b",
    r"\bapt(-get)?\s+install\b",
    r"\bbrew\s+install\b",
]

_REVERSIBLE_WRITE_PATTERNS = [
    r"\bgit\s+add\b",
    r"\bgit\s+stash\b",
    r"\becho\b.*>>",
]


def _matches_any(command: str, patterns: list[str]) -> str | None:
    for pat in patterns:
        if re.search(pat, command, flags=re.IGNORECASE):
            return pat
    return None


def classify_command(command: str) -> tuple[ActionClass, str]:
    """Classify a shell command. Returns (ActionClass, matched_pattern_or_reason)."""
    cmd = command.strip()
    if not cmd:
        return ActionClass.READ_ONLY, "empty command"

    if match := _matches_any(cmd, _DESTRUCTIVE_PATTERNS):
        return ActionClass.DESTRUCTIVE, f"matched destructive pattern: {match}"
    if match := _matches_any(cmd, _PRIVILEGED_PATTERNS):
        return ActionClass.PRIVILEGED, f"matched privileged pattern: {match}"
    if match := _matches_any(cmd, _EXTERNAL_SIDE_EFFECT_PATTERNS):
        return ActionClass.EXTERNAL_SIDE_EFFECT, f"matched external-side-effect pattern: {match}"
    if match := _matches_any(cmd, _MUTATING_PATTERNS):
        return ActionClass.MUTATING, f"matched mutating pattern: {match}"
    if match := _matches_any(cmd, _REVERSIBLE_WRITE_PATTERNS):
        return ActionClass.REVERSIBLE_WRITE, f"matched reversible-write pattern: {match}"

    _READ_HINTS = (
        "ls", "cat", "grep", "find", "pwd", "git status", "git log", "git diff",
        "git show", "echo", "which", "whoami", "uname", "python --version",
        "node --version", "git branch", "ps", "df", "du", "head", "tail", "wc",
    )
    if any(cmd.startswith(h) or f" {h}" in f" {cmd}" for h in _READ_HINTS[:6]) or cmd.split(" ")[0] in {
        "ls", "cat", "grep", "find", "pwd", "which", "whoami", "uname", "ps", "df", "du", "head", "tail", "wc",
    }:
        return ActionClass.READ_ONLY, "matched read-only allowlist"

    # Default: unknown commands are treated as mutating (conservative middle
    # ground) rather than read-only, so unfamiliar commands still get scrutiny.
    return ActionClass.MUTATING, "no pattern matched; defaulting to MUTATING (conservative)"


def classify_filesystem_write(path: str, *, overwrite_existing: bool) -> ActionClass:
    if overwrite_existing:
        return ActionClass.MUTATING
    return ActionClass.REVERSIBLE_WRITE


def classify_filesystem_delete(path: str, *, recursive: bool) -> ActionClass:
    return ActionClass.DESTRUCTIVE if recursive else ActionClass.MUTATING
