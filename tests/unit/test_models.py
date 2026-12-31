from collections.abc import Iterator

import pytest

from app.core import models
from app.core.settings import get_settings


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("GCP_PROJECT_ID", "demo-project")
    monkeypatch.setattr(models, "LocalEmbeddings", lambda: "local")
    get_settings.cache_clear()
    models.embeddings.cache_clear()
    yield
    get_settings.cache_clear()
    models.embeddings.cache_clear()


def test_a_vertex_failure_never_switches_to_the_local_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def down(**_: object) -> None:
        raise ConnectionError("vertex is down")

    monkeypatch.setattr(models, "GoogleGenerativeAIEmbeddings", down)
    with pytest.raises(ConnectionError):
        models.embeddings()


def test_without_a_project_the_local_model_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GCP_PROJECT_ID", "")
    get_settings.cache_clear()
    assert models.embeddings() == "local"
