"""Finds the SOPs, customer policy and past cases that fit one email."""

from langchain_core.documents import Document

from app.core import models
from app.core.settings import get_settings
from app.modules.records import repository as records
from app.modules.retrieval import dense, store
from app.modules.retrieval.schemas import MatchStatus, Reference, SopHit, SopSearchResult
from app.modules.retrieval.sources import GENERAL
from app.modules.triage.schemas import Analysis, Category, DisputeType

# Similarity (1 minus cosine distance), tuned on the sample emails with Vertex embeddings
NO_MATCH_BELOW = 0.52  # unrelated questions scored up to 0.49
WEAK_BELOW = 0.54  # right matches scored 0.55 to 0.71


def _references(found: list[tuple[Document, float]]) -> list[Reference]:
    return [
        Reference(doc_id=passage.metadata["doc_id"], excerpt=passage.page_content, score=score)
        for passage, score in found
    ]


def _marked_delivered(analysis: Analysis) -> bool:
    """Does an order named in the email show as delivered in our records?"""
    orders = records.find_orders_in(get_settings().sqlite_path, analysis.all_text())
    return any((order["delivery"] or {}).get("last_event") == "delivered" for order in orders)


def search(analysis: Analysis) -> SopSearchResult:
    """Up to 3 SOPs, the matching policy and 2 past cases, only for this kind of email."""
    nothing = SopSearchResult(status=MatchStatus.NO_MATCH, hits=[])
    stores = store.load_collections()
    if analysis.category is Category.NON_ACTIONABLE or not stores:
        return nothing
    # The one delivery SOP is for a parcel marked delivered. A late or lost parcel has none.
    if analysis.dispute_type is DisputeType.DELIVERY_ISSUE and not _marked_delivered(analysis):
        return nothing

    disputed = analysis.dispute_type is not None
    only = analysis.dispute_type.value if analysis.dispute_type else GENERAL
    vector = models.embeddings().embed_query(analysis.summary)  # embedded once, used three times

    closest, sops = dense.best(stores["sops"], vector, only, limit=3)
    if not sops or closest < NO_MATCH_BELOW:
        return nothing

    hits = [
        SopHit(
            sop_id=passage.metadata["doc_id"],
            version=passage.metadata["version"],
            section=passage.metadata["section"],
            excerpt=dense.whole(stores["sops"], passage.metadata["doc_id"]),
            score=score,
        )
        for passage, score in sops
    ]
    policies: list[tuple[Document, float]] = []
    history: list[tuple[Document, float]] = []
    if disputed:
        _, policies = dense.best(stores["policies"], vector, only, limit=1)
        _, history = dense.best(stores["history"], vector, only, limit=2)
    return SopSearchResult(
        status=MatchStatus.WEAK if closest < WEAK_BELOW else MatchStatus.MATCHED,
        hits=hits,
        policies=_references(policies),
        history=_references(history),
    )
