"""The Cloud Storage bucket, shared by case files and the search index."""

from functools import lru_cache
from typing import Any

from app.core.settings import get_settings


@lru_cache
def bucket() -> Any:
    """One client for the life of the app."""
    from google.cloud import storage  # type: ignore[attr-defined]

    return storage.Client().bucket(get_settings().bucket)
