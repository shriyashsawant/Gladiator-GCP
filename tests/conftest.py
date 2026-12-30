"""Tests build their databases in a temporary folder, never in backend/db."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.settings import get_settings


@pytest.fixture(autouse=True)
def temporary_databases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "edm.db"))
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
