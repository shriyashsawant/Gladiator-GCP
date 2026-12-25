"""Private Cloud Storage writes for intake."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from google.api_core.exceptions import PreconditionFailed

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.workflow.service import LOCK_SECONDS


def unavailable() -> AppError:
    return AppError(ErrorCode.STORAGE_UNAVAILABLE, "Upload storage is unavailable.", 503, True)


def _check_original(key: str, created: datetime) -> None:
    # Before the case exists, a competing uploader could still roll back this batch.
    if not key.endswith("/original.eml"):
        return
    if (datetime.now(UTC) - created).total_seconds() < LOCK_SECONDS:
        raise AppError(ErrorCode.BUSY, "This email is being uploaded. Retry later.", 409, True)


class Archive:
    def __init__(self) -> None:
        self.bucket = files.bucket()

    def check_private(self) -> None:
        self.bucket.reload(timeout=15)
        iam = self.bucket.iam_configuration
        if (iam.public_access_prevention != "enforced"
                or not iam.uniform_bucket_level_access_enabled):
            raise unavailable()

    def reference(self, key: str) -> str:
        return key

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
            _check_original(key, blob.time_created)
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


class LocalArchive:
    """Publish complete files atomically under the same paths used by cases.files.read."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def check_private(self) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def reference(self, key: str) -> str:
        return key

    def put(self, key: str, data: bytes, content_type: str) -> int | None:
        target = self.root / key
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent) as temp:
            temp.write(data)
            temp.flush()
            try:
                target.hardlink_to(temp.name)
            except FileExistsError:
                if target.is_symlink() or target.read_bytes() != data:
                    raise unavailable() from None
                _check_original(key, datetime.fromtimestamp(target.stat().st_mtime, UTC))
                return None
            return target.stat().st_ino

    def remove(self, key: str, generation: int) -> None:
        target = self.root / key
        if target.stat().st_ino == generation:
            target.unlink()


def get_archive() -> Archive | LocalArchive:
    settings = get_settings()
    if settings.bucket:
        return Archive()
    if settings.app_env == "local":
        return LocalArchive(settings.files_dir)
    raise unavailable()


class UploadBatch:
    def __init__(self, archive: Archive | LocalArchive) -> None:
        self.archive = archive
        self.created: dict[str, int] = {}
        self.cleanup_until = monotonic() + LOCK_SECONDS

    def put(self, key: str, data: bytes, content_type: str) -> str:
        generation = self.archive.put(key, data, content_type)
        if generation is not None:
            self.created[key] = generation
        elif key.endswith("/original.eml"):
            # Concurrent recovery of a previously interrupted batch may share attachments.
            self.cleanup_until = 0
        return self.archive.reference(key)

    def discard(self) -> None:
        # Delete the original last so a new submission cannot reuse a partial batch.
        for key, generation in reversed(self.created.items()):
            if monotonic() >= self.cleanup_until:
                break
            try:
                self.archive.remove(key, generation)
            except Exception:
                # Generation changed or deletion failed. Never delete a replacement.
                continue


@contextmanager
def staging(archive: Archive | LocalArchive) -> Iterator[UploadBatch]:
    """Clean up known partial writes before case publication starts."""
    batch = UploadBatch(archive)
    try:
        archive.check_private()
        yield batch
    except AppError:
        batch.discard()
        raise
    except Exception:
        batch.discard()
        raise unavailable() from None
