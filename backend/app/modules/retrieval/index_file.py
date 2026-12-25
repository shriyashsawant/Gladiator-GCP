"""The search index as one file: the SOP service writes it, the API reads it.

It lives at `sop-index/index.json` in the bucket, or in `files_dir` when there is no bucket.
"""

import json
import time
from pathlib import Path
from typing import Any

from app.core import models
from app.core.settings import get_settings
from app.modules.cases import files

NAME = "sop-index/index.json"
CHECK_EVERY = 60  # seconds between looks for a newer file

_cached: tuple[object, dict[str, Any]] | None = None
_checked = 0.0


def _model_name() -> str:
    local = isinstance(models.embeddings(), models.LocalEmbeddings)
    return "local" if local else get_settings().embedding_model


def publish(ids: list[str], texts: list[str], metadatas: list[dict[str, Any]]) -> None:
    """Embed the passages and replace the index in one write."""
    global _cached
    index = {
        "model": _model_name(),
        "ids": ids,
        "texts": texts,
        "metadatas": metadatas,
        "vectors": models.embeddings().embed_documents(texts),
    }
    data = json.dumps(index)
    if get_settings().bucket:
        files.bucket().blob(NAME).upload_from_string(data, content_type="application/json")
        _cached = None
        return
    target = Path(get_settings().files_dir) / NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.with_suffix(".tmp").write_text(data)
    target.with_suffix(".tmp").replace(target)
    _cached = None


def latest() -> tuple[object, dict[str, Any]] | None:
    """(version, index), or None if nothing is published. Rebuild when the version changes."""
    global _cached, _checked
    if _cached and time.monotonic() - _checked < CHECK_EVERY:
        return _cached
    if get_settings().bucket:
        blob = files.bucket().get_blob(NAME)  # one call: does it exist, and which version
        if blob is None:
            return None
        version: object = blob.generation
        read = blob.download_as_bytes
    else:
        target = Path(get_settings().files_dir) / NAME
        if not target.exists():
            return None
        version = target.stat().st_mtime_ns
        read = target.read_bytes
    if not _cached or _cached[0] != version:
        index = json.loads(read())
        if index["model"] != _model_name():
            raise RuntimeError(f"The index was built with {index['model']}, not {_model_name()}.")
        _cached = (version, index)
    _checked = time.monotonic()
    return _cached


def load_collections() -> dict[str, Any]:
    """Load a published snapshot into three in-memory Chroma collections."""
    import chromadb

    found = latest()
    if found is None:
        return {}
    index = found[1]
    client = chromadb.EphemeralClient()
    collections = {}
    existing = {collection.name for collection in client.list_collections()}
    for name in ("sops", "policies", "history"):
        if name in existing:
            client.delete_collection(name)
        collection = client.create_collection(name)
        positions = [i for i, metadata in enumerate(index["metadatas"])
                     if metadata["collection"] == name]
        if positions:
            collection.add(ids=[index["ids"][i] for i in positions],
                           documents=[index["texts"][i] for i in positions],
                           metadatas=[index["metadatas"][i] for i in positions],
                           embeddings=[index["vectors"][i] for i in positions])
        collections[name] = collection
    return collections
