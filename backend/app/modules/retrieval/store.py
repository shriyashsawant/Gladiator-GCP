"""Builds the search index, and loads it into ChromaDB."""

import shutil
from contextlib import suppress

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.shared_system_client import SharedSystemClient
from chromadb.errors import ChromaError, NotFoundError
from langchain_chroma import Chroma

from app.core.settings import get_settings
from app.modules.retrieval import index_file, sources

COLLECTIONS = ("sops", "policies", "history")


def reindex() -> None:
    """Read everything, then publish. A bad file stops it, and the old index stays."""
    passages = sources.all_passages()
    ids, texts, metadatas = (list(column) for column in zip(*passages, strict=True))
    index_file.publish(ids, texts, metadatas)


def _drop_old(client: ClientAPI, version: str) -> None:
    """A disk keeps every index, so remove old ones. The one before this stays:
    a search that started just before a rebuild may still be reading it."""
    names = [collection.name for collection in client.list_collections()]
    earlier = {int(name.rsplit("-", 1)[1]) for name in names} - {int(version)}
    keep = {version, str(max(earlier, default=0))}
    for name in names:
        if name.rsplit("-", 1)[1] not in keep:
            with suppress(NotFoundError):  # another request removed it first
                client.delete_collection(name)


def _open(path: str) -> ClientAPI:
    """The folder is only a copy of the published index, so a damaged one is thrown away."""
    try:
        return chromadb.PersistentClient(path=path)
    except ChromaError:
        shutil.rmtree(path, ignore_errors=True)
        SharedSystemClient.clear_system_cache()  # forget the connection to the old files
        return chromadb.PersistentClient(path=path)


def load_collections() -> dict[str, Chroma]:
    """The published index as three LangChain stores, kept on disk and ready for search."""
    found = index_file.latest()
    if found is None:
        return {}
    version, index = found
    client = _open(get_settings().chroma_path)
    _drop_old(client, str(version))
    stores = {}
    for name in COLLECTIONS:
        # The version is in the name, so a newer index gets a fresh collection.
        collection = client.get_or_create_collection(
            f"{name}-{version}", metadata={"hnsw:space": "cosine"}
        )
        rows = [i for i, about in enumerate(index["metadatas"]) if about["collection"] == name]
        # Fill an empty or half-written copy. The vectors are ready, so nothing is embedded here.
        if rows and collection.count() != len(rows):
            collection.upsert(
                ids=[index["ids"][i] for i in rows],
                documents=[index["texts"][i] for i in rows],
                metadatas=[index["metadatas"][i] for i in rows],
                embeddings=[index["vectors"][i] for i in rows],
            )
        stores[name] = Chroma(client=client, collection_name=collection.name)
    return stores
