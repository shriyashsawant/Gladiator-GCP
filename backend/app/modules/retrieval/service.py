"""Builds the search index from the SOPs, customer policies and past cases, and searches it.

A file is read from the bucket, or from the repository's `dataset/` folder when there is no bucket.
The documents are PDFs. The bucket has the same folders as `dataset/rag/`, plus `rules/`.
"""

import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from pypdf import PdfReader

from app.core import models
from app.core.settings import get_settings
from app.modules.cases import files
from app.modules.records import repository as records
from app.modules.retrieval import index_file
from app.modules.retrieval.schemas import MatchStatus, Reference, SopHit, SopSearchResult
from app.modules.triage.schemas import Analysis, Category, DisputeType

COLLECTIONS = ("sops", "policies", "history")

# The headings that are searched. The others (audit, privacy, tags) read the same in every SOP.
SOP_HEADINGS = (
    "Purpose and applicability",
    "Procedure",
    "Required evidence",
    "Recommended outcome",
    "Escalation",
)
POLICY_HEADINGS = (
    "Scope",
    "What we promise",
    "What we need from you",
    "How long it takes",
    "How we decide",
    "Not covered",
)
OTHER_HEADINGS = (
    "Privacy, security and approval controls",
    "Audit record",
    "Retrieval tags",
    "If you disagree",
)

GENERAL = "GENERAL_QUERY"  # marks the SOPs that are about no kind of dispute

# Similarity (1 minus cosine distance), tuned on the sample emails with Vertex embeddings
NO_MATCH_BELOW = 0.52  # unrelated questions scored up to 0.49
WEAK_BELOW = 0.54  # right matches scored 0.55 to 0.71

# One passage: (id, text to search, where it came from)
Passage = tuple[str, str, dict[str, Any]]


# ---- Reading the source files ----


def _read(path: str) -> bytes:
    if get_settings().bucket:
        return bytes(files.bucket().blob(path).download_as_bytes())
    data = Path(get_settings().data_dir)
    return (data / path if path.startswith("rules/") else data / "rag" / path).read_bytes()


def _pdf_sections(path: str, headings: tuple[str, ...]) -> list[tuple[str, str]]:
    """(heading, text) for each wanted heading of a PDF, in order."""
    pages = PdfReader(io.BytesIO(_read(path))).pages
    text = unicodedata.normalize("NFKC", "\n".join(page.extract_text() for page in pages))
    found: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.strip() in headings + OTHER_HEADINGS:
            found.append((line.strip(), []))
        elif found:  # lines above the first heading are the document header
            found[-1][1].append(line.strip())
    return [(heading, " ".join(lines)) for heading, lines in found if heading in headings]


def _passages(
    kind: str, doc_id: str, title: str, version: str, path: str, types: list[str]
) -> list[Passage]:
    """One passage for each section. Each dispute type becomes a field to filter on."""
    headings = SOP_HEADINGS if kind == "sops" else POLICY_HEADINGS
    passages = []
    for number, (section, body) in enumerate(_pdf_sections(path, headings), start=1):
        metadata: dict[str, Any] = {
            "collection": kind,
            "doc_id": doc_id,
            "version": version,
            "section": section,
        }
        metadata.update(dict.fromkeys(types, "yes"))
        text = f"{title}: {section}\n{body}"  # the title names the document in every passage
        passages.append((f"{kind}:{doc_id}:{number}", text, metadata))
    return passages


# ---- One function for each collection ----


def _sops() -> list[Passage]:
    rules = json.loads(_read("rules/sop_rules.json"))["rules"]
    types = {rule["sop_id"]: rule["dispute_types"] or [GENERAL] for rule in rules}
    passages = []
    for row in json.loads(_read("sops/sop_index.json"))["policies"]:
        about = row["metadata"]
        if about["document_status"] != "retired":
            passages += _passages(
                "sops",
                row["sop_id"],
                row["title"],
                about["document_version"],
                "sops/" + row["file"],
                types[row["sop_id"]],
            )
    return passages


def _policies() -> list[Passage]:
    passages = []
    for row in json.loads(_read("policies/policy_index.json"))["policies"]:
        passages += _passages(
            "policies",
            row["policy_id"],
            row["title"],
            row["version"],
            "policies/" + row["file"],
            [row["dispute_type"]],
        )
    return passages


def _history() -> list[Passage]:
    """One passage for each past case."""
    passages = []
    for line in _read("history/history.jsonl").decode().splitlines():
        row = json.loads(line)
        text = f"{row['complaint']}\n{row['finding']}\n{row['decision']}"
        metadata = {
            "collection": "history",
            "doc_id": row["history_id"],
            row["dispute_type"]: "yes",
        }
        passages.append((f"history:{row['history_id']}", text, metadata))
    return passages


# ---- Build and load ----


def reindex() -> None:
    """Read everything, then publish. A bad file stops it, and the old index stays."""
    passages = _sops() + _policies() + _history()
    ids, texts, metadatas = (list(column) for column in zip(*passages, strict=True))
    index_file.publish(ids, texts, metadatas)


def load_collections() -> dict[str, Chroma]:
    """The published index as three in-memory LangChain stores, ready for search."""
    found = index_file.latest()
    if found is None:
        return {}
    version, index = found
    client = chromadb.EphemeralClient()
    stores = {}
    for name in COLLECTIONS:
        # The version is in the name, so a newer index gets a fresh collection.
        collection = client.get_or_create_collection(
            f"{name}-{version}", metadata={"hnsw:space": "cosine"}
        )
        rows = [i for i, about in enumerate(index["metadatas"]) if about["collection"] == name]
        if rows and collection.count() == 0:  # the vectors are ready, so nothing is embedded here
            collection.add(
                ids=[index["ids"][i] for i in rows],
                documents=[index["texts"][i] for i in rows],
                metadatas=[index["metadatas"][i] for i in rows],
                embeddings=[index["vectors"][i] for i in rows],
            )
        stores[name] = Chroma(client=client, collection_name=collection.name)
    return stores


# ---- Search ----


def _best(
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


def _references(found: list[tuple[Document, float]]) -> list[Reference]:
    return [
        Reference(doc_id=passage.metadata["doc_id"], excerpt=passage.page_content, score=score)
        for passage, score in found
    ]


def _marked_delivered(analysis: Analysis) -> bool:
    """Does an order named in the email show as delivered in our records?"""
    text = " ".join([analysis.summary, *(entity.value for entity in analysis.entities)])
    orders = [
        records.find_order(get_settings().sqlite_path, number)
        for number in re.findall(r"ORD-\d+", text)
    ]
    return any(
        order and (order["delivery"] or {}).get("last_event") == "delivered" for order in orders
    )


def search(analysis: Analysis) -> SopSearchResult:
    """Up to 3 SOPs, the matching policy and 2 past cases, only for this kind of email."""
    nothing = SopSearchResult(status=MatchStatus.NO_MATCH, hits=[])
    stores = load_collections()
    if analysis.category is Category.NON_ACTIONABLE or not stores:
        return nothing
    # The one delivery SOP is for a parcel marked delivered. A late or lost parcel has none.
    if analysis.dispute_type is DisputeType.DELIVERY_ISSUE and not _marked_delivered(analysis):
        return nothing

    disputed = analysis.dispute_type is not None
    only = analysis.dispute_type.value if analysis.dispute_type else GENERAL
    vector = models.embeddings().embed_query(analysis.summary)  # embedded once, used three times

    sops = _best(stores["sops"], vector, only, limit=3)
    if not sops or sops[0][1] < NO_MATCH_BELOW:
        return nothing

    hits = [
        SopHit(
            sop_id=passage.metadata["doc_id"],
            version=passage.metadata["version"],
            section=passage.metadata["section"],
            excerpt=passage.page_content,
            score=score,
        )
        for passage, score in sops
    ]
    policies = _best(stores["policies"], vector, only, limit=1) if disputed else []
    history = _best(stores["history"], vector, only, limit=2) if disputed else []
    return SopSearchResult(
        status=MatchStatus.WEAK if sops[0][1] < WEAK_BELOW else MatchStatus.MATCHED,
        hits=hits,
        policies=_references(policies),
        history=_references(history),
    )
