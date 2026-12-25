"""The search index as one file: the SOP service writes it, the API reads it.

It lives at `sop-index/index.json` in the bucket, or in `files_dir` when there is no bucket.
"""

import json
import time
from pathlib import Path
from typing import Any

from app.core import models
from app.core.settings import get_settings

NAME = "sop-index/index.json"
CHECK_EVERY = 60  # seconds between looks for a newer file

_cached: tuple[object, dict[str, Any]] | None = None
_checked = 0.0


def _model_name() -> str:
    local = isinstance(models.embeddings(), models.LocalEmbeddings)
    return "local" if local else get_settings().embedding_model


def _blob() -> Any:
    from google.cloud import storage  # type: ignore[attr-defined]

    return storage.Client().bucket(get_settings().bucket).blob(NAME)


def publish(ids: list[str], texts: list[str], metadatas: list[dict[str, Any]]) -> None:
    """Embed the passages and replace the index in one write."""
    index = {
        "model": _model_name(),
        "ids": ids,
        "texts": texts,
        "metadatas": metadatas,
        "vectors": models.embeddings().embed_documents(texts),
    }
    data = json.dumps(index)
    if get_settings().bucket:
        _blob().upload_from_string(data, content_type="application/json")
        return
    target = Path(get_settings().files_dir) / NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.with_suffix(".tmp").write_text(data)
    target.with_suffix(".tmp").replace(target)


def latest() -> tuple[object, dict[str, Any]] | None:
    """(version, index), or None if nothing is published. Rebuild when the version changes."""
    global _cached, _checked
    if _cached and time.monotonic() - _checked < CHECK_EVERY:
        return _cached
    if get_settings().bucket:
        blob = _blob()
        if not blob.exists():
            return None
        blob.reload()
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
