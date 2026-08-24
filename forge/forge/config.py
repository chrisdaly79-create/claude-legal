"""Environment-driven configuration. Single source of truth for runtime settings."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_ENV_LOADED = False


def _ensure_env_loaded() -> None:
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    # Walk up from cwd looking for a .env, then fall back to the package's own dir.
    here = Path.cwd()
    for candidate in [here, *here.parents]:
        env_path = candidate / ".env"
        if env_path.exists():
            load_dotenv(env_path)
            break
    else:
        load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    _ENV_LOADED = True


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    v = os.environ.get(name)
    try:
        return int(v) if v else default
    except ValueError:
        return default


@dataclass
class Settings:
    provider: str = "ollama"
    model: str = "llama3.1"
    validator_model: str = ""

    ollama_base_url: str = "http://localhost:11434"
    openai_compatible_base_url: str = "http://localhost:1234/v1"
    openai_compatible_api_key: str = ""
    anthropic_api_key: str = ""
    openrouter_api_key: str = ""

    searxng_base_url: str = ""
    brave_api_key: str = ""
    tavily_api_key: str = ""
    exa_api_key: str = ""

    permission_profile: str = "BUILD"
    workspace_dir: str = "."

    max_model_calls: int = 40
    max_tool_calls: int = 40
    max_research_queries: int = 8
    max_seconds: int = 300

    memory_db: str = "./forge_memory.sqlite3"
    log_level: str = "INFO"

    selector_weights: dict = field(default_factory=lambda: {
        "correctness": 3.0,
        "success_probability": 2.5,
        "goal_value": 2.0,
        "reliability": 1.5,
        "reversibility": 1.0,
        "implementation_effort": -1.0,
        "user_effort": -1.5,
        "execution_time": -0.5,
        "cost": -1.0,
        "risk_of_failure": -2.0,
        "unnecessary_complexity": -1.0,
    })

    @classmethod
    def load(cls) -> "Settings":
        _ensure_env_loaded()
        return cls(
            provider=os.environ.get("FORGE_PROVIDER", "ollama"),
            model=os.environ.get("FORGE_MODEL", "llama3.1"),
            validator_model=os.environ.get("FORGE_VALIDATOR_MODEL", ""),
            ollama_base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            openai_compatible_base_url=os.environ.get(
                "OPENAI_COMPATIBLE_BASE_URL", "http://localhost:1234/v1"
            ),
            openai_compatible_api_key=os.environ.get("OPENAI_COMPATIBLE_API_KEY", ""),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            searxng_base_url=os.environ.get("SEARXNG_BASE_URL", ""),
            brave_api_key=os.environ.get("BRAVE_SEARCH_API_KEY", ""),
            tavily_api_key=os.environ.get("TAVILY_API_KEY", ""),
            exa_api_key=os.environ.get("EXA_API_KEY", ""),
            permission_profile=os.environ.get("FORGE_PERMISSION_PROFILE", "BUILD"),
            workspace_dir=os.environ.get("FORGE_WORKSPACE_DIR", "."),
            max_model_calls=_int("FORGE_MAX_MODEL_CALLS", 40),
            max_tool_calls=_int("FORGE_MAX_TOOL_CALLS", 40),
            max_research_queries=_int("FORGE_MAX_RESEARCH_QUERIES", 8),
            max_seconds=_int("FORGE_MAX_SECONDS", 300),
            memory_db=os.environ.get("FORGE_MEMORY_DB", "./forge_memory.sqlite3"),
            log_level=os.environ.get("FORGE_LOG_LEVEL", "INFO"),
        )


def get_settings() -> Settings:
    return Settings.load()
