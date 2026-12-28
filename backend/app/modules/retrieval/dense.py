"""Dense search by meaning, then documents re-ranked by their best passages (docs/EVALUATION.md)."""

from langchain_chroma import Chroma
from langchain_core.documents import Document

EVERY = 1000  # more than any one filter can match
BEST_PASSAGES = 3  # a document is ranked by the average of this many


def _average(passages: list[tuple[Document, float]]) -> float:
    top = passages[:BEST_PASSAGES]
    return sum(score for _, score in top) / len(top)


def best(
    store: Chroma, vector: list[float], only: str, limit: int
) -> tuple[float, list[tuple[Document, float]]]:
    """Up to `limit` documents marked `only`, best first.

    Each comes as its closest passage with that passage's similarity (1 minus cosine distance).
    The number returned first is the closest similarity of all, which decides match or no match.
    """
    found = store.similarity_search_by_vector_with_relevance_scores(
        vector, k=EVERY, filter={only: "yes"}
    )
    documents: dict[str, list[tuple[Document, float]]] = {}
    for passage, distance in found:  # closest first, so each list is closest first too
        scored = (passage, round(1 - distance, 3))
        documents.setdefault(passage.metadata["doc_id"], []).append(scored)

    ranked = sorted(documents.values(), key=_average, reverse=True)
    closest = round(1 - found[0][1], 3) if found else 0.0
    return closest, [passages[0] for passages in ranked[:limit]]
