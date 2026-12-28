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


def vertex_that_says(message: str) -> type:
    class Vertex:
        def __init__(self, **_: object) -> None:
            pass

        def embed_query(self, _: str) -> list[float]:
            raise RuntimeError(message)

    return Vertex


def test_a_full_quota_keeps_vertex(monkeypatch: pytest.MonkeyPatch) -> None:
    vertex = vertex_that_says("429 RESOURCE_EXHAUSTED")
    monkeypatch.setattr(models, "GoogleGenerativeAIEmbeddings", vertex)
    assert isinstance(models.embeddings(), vertex)


def test_no_access_uses_the_local_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models, "GoogleGenerativeAIEmbeddings", vertex_that_says("403 denied"))
    assert models.embeddings() == "local"
