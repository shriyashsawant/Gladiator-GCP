"""Builds the search index, and loads it into ChromaDB."""

import chromadb
from langchain_chroma import Chroma

from app.core.settings import get_settings
from app.modules.retrieval import index_file, sources

COLLECTIONS = ("sops", "policies", "history")


def reindex() -> None:
    """Read everything, then publish. A bad file stops it, and the old index stays."""
    passages = sources.all_passages()
    ids, texts, metadatas = (list(column) for column in zip(*passages, strict=True))
    index_file.publish(ids, texts, metadatas)


def load_collections() -> dict[str, Chroma]:
    """The published index as three LangChain stores, kept on disk and ready for search."""
    found = index_file.latest()
    if found is None:
        return {}
    version, index = found
    client = chromadb.PersistentClient(path=get_settings().chroma_path)
    for old in client.list_collections():  # a disk keeps earlier indexes until removed
        if not old.name.endswith(f"-{version}"):
            client.delete_collection(old.name)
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
