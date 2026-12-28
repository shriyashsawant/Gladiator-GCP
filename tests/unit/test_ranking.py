from typing import Any

from langchain_core.documents import Document

from app.modules.retrieval import dense


class Store:
    """Stands in for Chroma: (document, distance) pairs, closest first."""

    def __init__(self, *found: tuple[str, float]) -> None:
        self.found = [(Document(page_content="", metadata={"doc_id": d}), x) for d, x in found]

    def similarity_search_by_vector_with_relevance_scores(self, *_: Any, **__: Any) -> Any:
        return self.found


def test_a_document_is_ranked_by_its_best_passages_not_only_the_closest() -> None:
    store = Store(("one-lucky", 0.1), ("steady", 0.2), ("steady", 0.2), ("one-lucky", 0.8))
    closest, found = dense.best(store, [], "x", limit=2)  # type: ignore[arg-type]
    assert [passage.metadata["doc_id"] for passage, _ in found] == ["steady", "one-lucky"]
    assert closest == 0.9  # match or no match still depends on the single closest passage


def test_nothing_found() -> None:
    assert dense.best(Store(), [], "x", limit=3) == (0.0, [])  # type: ignore[arg-type]
