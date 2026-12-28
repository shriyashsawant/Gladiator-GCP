"""Dense search: the passages whose meaning is closest to the email."""

from langchain_chroma import Chroma
from langchain_core.documents import Document


def best(
    store: Chroma, vector: list[float], only: str, limit: int
) -> list[tuple[Document, float]]:
    """The closest documents marked `only`: one passage each, with its similarity."""
    found = store.similarity_search_by_vector_with_relevance_scores(
        vector, k=20, filter={only: "yes"}
    )
    best: dict[str, tuple[Document, float]] = {}
    for passage, distance in found:  # closest first, so keep the first of each document
        best.setdefault(passage.metadata["doc_id"], (passage, round(1 - distance, 3)))
    return list(best.values())[:limit]
