"""Builds the search index from the SOPs, customer policies and past cases, and searches it.

A file is read from the bucket, or from the repository's `dataset/` folder when there is no bucket.
The documents are PDFs. The bucket has the same folders as `dataset/rag/`, plus `rules/`.
"""

import io
import json
import unicodedata
from pathlib import Path
from typing import Any

import chromadb
from pypdf import PdfReader

from app.core import models
from app.core.settings import get_settings
from app.modules.cases import files
from app.modules.retrieval import index_file
from app.modules.retrieval.schemas import MatchStatus, Reference, SopHit, SopSearchResult
from app.modules.triage.schemas import Analysis, Category

COLLECTIONS = ("sops", "policies", "history")

# The headings that are searched. The others (audit, privacy, tags) read the same in every SOP.
SOP_HEADINGS = (
    "Purpose and applicability", "Procedure", "Required evidence", "Recommended outcome",
    "Escalation",
)
POLICY_HEADINGS = (
    "Scope", "What we promise", "What we need from you", "How long it takes", "How we decide",
    "Not covered",
)
OTHER_HEADINGS = (
    "Privacy, security and approval controls", "Audit record", "Retrieval tags", "If you disagree",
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
    """One passage for each section. Each dispute type becomes a yes/no field to filter on."""
    headings = SOP_HEADINGS if kind == "sops" else POLICY_HEADINGS
    passages = []
    for number, (section, body) in enumerate(_pdf_sections(path, headings), start=1):
        metadata: dict[str, Any] = {
            "collection": kind, "doc_id": doc_id, "version": version, "section": section,
        }
        metadata.update({name: True for name in types})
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
                "sops", row["sop_id"], row["title"], about["document_version"],
                "sops/" + row["file"], types[row["sop_id"]],
            )
    return passages


def _policies() -> list[Passage]:
    passages = []
    for row in json.loads(_read("policies/policy_index.json"))["policies"]:
        passages += _passages(
            "policies", row["policy_id"], row["title"], row["version"],
            "policies/" + row["file"], [row["dispute_type"]],
        )
    return passages


def _history() -> list[Passage]:
    """One passage for each past case."""
    passages = []
    for line in _read("history/history.jsonl").decode().splitlines():
        row = json.loads(line)
        text = f"{row['complaint']}\n{row['finding']}\n{row['decision']}"
        metadata = {"collection": "history", "doc_id": row["history_id"], row["dispute_type"]: True}
        passages.append((f"history:{row['history_id']}", text, metadata))
    return passages


# ---- Build and load ----


def reindex() -> None:
    """Read everything, then publish. A bad file stops it, and the old index stays."""
    passages = _sops() + _policies() + _history()
    ids, texts, metadatas = (list(column) for column in zip(*passages, strict=True))
    index_file.publish(ids, texts, metadatas)


def load_collections() -> dict[str, Any]:
    """The published index as three in-memory Chroma collections, ready for search."""
    found = index_file.latest()
    if found is None:
        return {}
    version, index = found
    client = chromadb.EphemeralClient()
    collections = {}
    for name in COLLECTIONS:
        # The version is in the name, so a newer index gets a fresh collection.
        collection = client.get_or_create_collection(
            f"{name}-{version}", metadata={"hnsw:space": "cosine"}
        )
        rows = [i for i, about in enumerate(index["metadatas"]) if about["collection"] == name]
        if rows and collection.count() == 0:
            collection.add(
                ids=[index["ids"][i] for i in rows],
                documents=[index["texts"][i] for i in rows],
                metadatas=[index["metadatas"][i] for i in rows],
                embeddings=[index["vectors"][i] for i in rows],
            )
        collections[name] = collection
    return collections


# ---- Search ----


def _best(collection: Any, vector: list[float], only: str | None, limit: int) -> list[Reference]:
    """The closest documents, one passage each, among those marked `only`."""
    found = collection.query(
        query_embeddings=[vector], n_results=20, where={only: True} if only else None
    )
    best: dict[str, Reference] = {}
    for text, about, distance in zip(
        found["documents"][0], found["metadatas"][0], found["distances"][0], strict=True
    ):
        doc_id = about["doc_id"]  # results come closest first, so keep the first of each
        hit = Reference(doc_id=doc_id, excerpt=text, score=round(1 - distance, 3))
        best.setdefault(doc_id, hit)
    return list(best.values())[:limit]


def search(analysis: Analysis) -> SopSearchResult:
    """Up to 3 SOPs, the matching policy and 2 past cases, only for this kind of email."""
    nothing = SopSearchResult(status=MatchStatus.NO_MATCH, hits=[])
    collections = load_collections()
    if analysis.category is Category.NON_ACTIONABLE or not collections:
        return nothing

    disputed = analysis.category is Category.DISPUTE and analysis.dispute_type is not None
    only = analysis.dispute_type.value if disputed and analysis.dispute_type else GENERAL
    vector = models.embeddings().embed_query(analysis.summary)

    sops = _best(collections["sops"], vector, only, limit=3)
    if not sops or sops[0].score < NO_MATCH_BELOW:
        return nothing

    hits = []
    for sop in sops:
        about = collections["sops"].get(where={"doc_id": sop.doc_id}, limit=1)["metadatas"][0]
        heading = sop.excerpt.splitlines()[0]  # "title: section"
        hits.append(SopHit(
            sop_id=sop.doc_id, version=about["version"], section=heading.split(": ", 1)[1],
            excerpt=sop.excerpt, score=sop.score,
        ))
    return SopSearchResult(
        status=MatchStatus.WEAK if sops[0].score < WEAK_BELOW else MatchStatus.MATCHED,
        hits=hits,
        policies=_best(collections["policies"], vector, only, limit=1) if disputed else [],
        history=_best(collections["history"], vector, only, limit=2) if disputed else [],
    )
