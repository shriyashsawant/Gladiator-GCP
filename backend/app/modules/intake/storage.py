"""Private Cloud Storage writes for intake."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from google.api_core.exceptions import PreconditionFailed
from google.cloud.storage import Client  # type: ignore[import-untyped]

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError


def unavailable() -> AppError:
    return AppError(ErrorCode.STORAGE_UNAVAILABLE, "Upload storage is unavailable.", 503, True)


class Archive:
    def __init__(self, bucket_name: str) -> None:
        self.bucket = Client().bucket(bucket_name)

    def check_private(self) -> None:
        self.bucket.reload(timeout=15)
        iam = self.bucket.iam_configuration
        if (iam.public_access_prevention != "enforced"
                or not iam.uniform_bucket_level_access_enabled):
            raise unavailable()

    def reference(self, key: str) -> str:
        return f"gs://{self.bucket.name}/{key}"

    def put(self, key: str, data: bytes, content_type: str) -> int | None:
        blob = self.bucket.blob(key)
        blob.content_disposition = "attachment"
        blob.cache_control = "private, no-store"
        try:
            blob.upload_from_string(
                data, content_type=content_type, if_generation_match=0, timeout=30,
            )
        except PreconditionFailed:
            # Only reuse a prior attempt if its actual stored bytes match.
            blob.reload(timeout=15)
            if blob.size != len(data) or blob.content_type != content_type:
                raise unavailable() from None
            prior = blob.download_as_bytes(
                if_generation_match=blob.generation, raw_download=True, timeout=30,
            )
            if prior != data:
                raise unavailable() from None
            return None
        return int(blob.generation)

    def remove(self, key: str, generation: int) -> None:
        self.bucket.blob(key).delete(if_generation_match=generation, timeout=15)


@lru_cache
def get_archive() -> Archive:
    bucket = get_settings().storage_bucket
    if not bucket:
        raise unavailable()
    return Archive(bucket)


class UploadBatch:
    def __init__(self, archive: Archive) -> None:
        self.archive = archive
        self.created: dict[str, int] = {}

    def put(self, key: str, data: bytes, content_type: str) -> str:
        generation = self.archive.put(key, data, content_type)
        if generation is not None:
            self.created[key] = generation
        return self.archive.reference(key)

    def discard(self) -> None:
        for key, generation in self.created.items():
            try:
                self.archive.remove(key, generation)
            except Exception:
                # Generation changed or deletion failed. Never delete a replacement.
                continue


@contextmanager
def staging(archive: Archive) -> Iterator[UploadBatch]:
    """Clean up known partial writes before case publication starts."""
    batch = UploadBatch(archive)
    try:
        archive.check_private()
        yield batch
    except Exception:
        batch.discard()
        raise unavailable() from None
