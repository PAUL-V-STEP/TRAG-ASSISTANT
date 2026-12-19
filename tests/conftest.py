from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from assistant_api.settings import SPECS


@pytest.fixture(autouse=True)
def isolate_local_configuration(monkeypatch):
    """Unit-тесты не зависят от реальных .env и секретов разработчика."""
    for spec in SPECS:
        monkeypatch.delenv(spec.name, raising=False)
    monkeypatch.setattr("assistant_api.settings._parse_env_file", lambda path: {})
