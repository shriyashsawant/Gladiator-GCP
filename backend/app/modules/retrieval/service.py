"""Builds the search index from the SOPs, customer policies and past cases.

A file is read from the bucket, or from the repository's `dataset/` folder when there is no bucket.
"""

import json
import re
from pathlib import Path
from typing import Any

import chromadb

from app.core.settings import get_settings
from app.errors.domain import not_built
from app.modules.cases import files
from app.modules.retrieval import index_file
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis

COLLECTIONS = ("sops", "policies", "history")

# One passage: (id, text to search, where it came from)
Passage = tuple[str, str, dict[str, str]]


# ---- Reading the source files ----


def _read(path: str) -> str:
    if get_settings().bucket:
        return str(files.bucket().blob(path).download_as_text(encoding="utf-8"))
    data = Path(get_settings().records_path).parent  # the dataset folder
    return (data / path).read_text(encoding="utf-8")


def _sections(kind: str, doc_id: str, version: str, path: str) -> list[Passage]:
    """One passage for each `## ` heading of a Markdown document."""
    title, *parts = re.split(r"(?m)^## ", _read(path))
    heading = title.strip().splitlines()[0].lstrip("# ")  # names the document in every passage
    passages = []
    for number, part in enumerate(parts, start=1):
        section, _, body = part.partition("\n")
        metadata = {"collection": kind, "doc_id": doc_id, "version": version, "section": section}
        text = f"{heading}: {section}\n{body.strip()}"
        passages.append((f"{kind}:{doc_id}:{number}", text, metadata))
    return passages


# ---- One function for each collection ----


def _sops() -> list[Passage]:
    passages = []
    for row in json.loads(_read("sops/sop_index.json"))["policies"]:
        about = row["metadata"]
        if about["document_status"] != "retired":
            path = "sops/" + row["source_markdown"]
            passages += _sections("sops", row["sop_id"], about["document_version"], path)
    return passages


def _policies() -> list[Passage]:
    passages = []
    for row in json.loads(_read("policies/policy_index.json"))["policies"]:
        path = "policies/" + row["file"]
        passages += _sections("policies", row["policy_id"], row["version"], path)
    return passages


def _history() -> list[Passage]:
    """One passage for each past case."""
    path = "history/history.jsonl" if get_settings().bucket else "history.jsonl"
    passages = []
    for line in _read(path).splitlines():
        row = json.loads(line)
        text = f"{row['complaint']}\n{row['finding']}\n{row['decision']}"
        metadata = {"collection": "history", "doc_id": row["history_id"]}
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


# ---- Search (EDM-08, not written yet) ----


def search(analysis: Analysis) -> SopSearchResult:
    raise not_built("EDM-08")
