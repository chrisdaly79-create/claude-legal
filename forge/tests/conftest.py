import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from forge.config import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings()
    s.provider = "mock"
    s.workspace_dir = str(tmp_path)
    s.memory_db = str(tmp_path / "memory.sqlite3")
    return s
