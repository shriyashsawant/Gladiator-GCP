from io import BytesIO
from typing import Any
from unittest.mock import Mock

import pytest
from google.api_core.exceptions import PreconditionFailed
from upload_helpers import FakeArchive, email, pdf, png

from app.core.identity import Role, User
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.store import FirestoreDocuments, MemoryDocuments
from app.modules.intake import storage, uploads
from app.modules.workflow import checkpoint, service

OFFICER = User(user_id="officer", role=Role.OFFICER)
AGENT = User(user_id="agent", role=Role.AGENT)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    result = MemoryDocuments()
    monkeypatch.setattr(uploads, "get_store", lambda: result)
    monkeypatch.setattr(checkpoint, "get_store", lambda: result)
    result.write("test", {"status": "RECEIVED", "version": 1})
    return result


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> FakeArchive:
    result = FakeArchive()
    monkeypatch.setattr(uploads, "get_archive", lambda: result)
    return result


def send_pdf() -> None:
    uploads.upload_document("test", AGENT, "../../private.pdf", "application/pdf", BytesIO(pdf()))


@pytest.mark.parametrize("change", [{"assigned_to": "other"}, {"status": "APPROVED"},
                                     {"version": 2, "document_refs": ["other-file"]}])
def test_change_during_upload_cancels_publication(
    store: MemoryDocuments, archive: FakeArchive, monkeypatch: pytest.MonkeyPatch,
    change: dict[str, Any],
) -> None:
    put = archive.put

    def change_case(key: str, data: bytes, content_type: str) -> int | None:
        store.write("test", change)
        return put(key, data, content_type)

    monkeypatch.setattr(archive, "put", change_case)
    with pytest.raises(AppError) as error:
        send_pdf()
    assert error.value.http_status == 409
    assert store.get("test") == {"status": "RECEIVED", "version": 1, "locked_until": None, **change}
    assert not archive.data


def test_busy_case_and_safe_key(store: MemoryDocuments, archive: FakeArchive) -> None:
    with service.locked_case("test"), pytest.raises(AppError) as busy:
        send_pdf()
    assert busy.value.http_status == 409
    assert not archive.data
    send_pdf()
    key = next(iter(archive.data))
    assert key.startswith("cases/test/") and key.endswith(".pdf")
    assert "private" not in key and ".." not in key


@pytest.mark.parametrize("committed", [False, True])
def test_failed_case_write_preserves_published_objects_only(
    store: MemoryDocuments, archive: FakeArchive, monkeypatch: pytest.MonkeyPatch, committed: bool,
) -> None:
    write = store.write_if_unchanged

    def failure(*args: Any) -> None:
        if committed:
            write(*args)
        raise RuntimeError("private backend details")

    monkeypatch.setattr(store, "write_if_unchanged", failure)
    with pytest.raises(AppError) as error:
        send_pdf()
    assert error.value.http_status == 503
    assert bool(archive.data) == committed
    assert bool(store.data["test"].get("document_refs")) == committed


def test_replay_protects_other_assignees_and_document_text(
    store: MemoryDocuments, archive: FakeArchive,
) -> None:
    raw = email().as_bytes()
    case = uploads.upload_email(OFFICER, "case.eml", None, BytesIO(raw))
    store.write(case.case_id, {"body": "sensitive extracted document"})
    with pytest.raises(AppError) as denied:
        uploads.upload_email(AGENT, "case.eml", None, BytesIO(raw))
    assert denied.value.http_status == 404
    replay = uploads.upload_email(OFFICER, "case.eml", None, BytesIO(raw))
    assert replay == case
    assert archive.calls == 1


def test_inline_image_is_validated_before_storing_original(
    store: MemoryDocuments, archive: FakeArchive,
) -> None:
    for data in (png() + b"trailing bytes", png()):
        message = email()
        message.add_related(data, maintype="image", subtype="png", cid="<inline@example.test>")
        raw = message.as_bytes()
        if data != png():
            with pytest.raises(AppError) as error:
                uploads.upload_email(AGENT, "m.eml", None, BytesIO(raw))
            assert error.value.http_status == 422
            assert archive.calls == 0
        else:
            case = uploads.upload_email(AGENT, "m.eml", None, BytesIO(raw))
            assert len(case.image_refs) == 1
            assert raw in archive.data.values() and data in archive.data.values()


def test_existing_object_requires_matching_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Mock()
    monkeypatch.setattr(files, "bucket", client)
    archive = storage.Archive()
    blob = archive.bucket.blob.return_value
    blob.upload_from_string.side_effect = PreconditionFailed("existing")
    blob.size, blob.generation, blob.content_type = 3, 4, "image/png"
    blob.download_as_bytes.return_value = b"bad"
    with pytest.raises(AppError):
        archive.put("key", b"abc", "image/png")
    blob.download_as_bytes.return_value = b"abc"
    assert archive.put("key", b"abc", "image/png") is None
    assert blob.download_as_bytes.call_args.kwargs["if_generation_match"] == 4
    assert blob.upload_from_string.call_args.kwargs["if_generation_match"] == 0


@pytest.mark.parametrize(("pap", "uniform"), [("inherited", True), ("enforced", False)])
def test_storage_requires_private_bucket(
    monkeypatch: pytest.MonkeyPatch, pap: str, uniform: bool,
) -> None:
    monkeypatch.setattr(files, "bucket", Mock())
    archive = storage.Archive()
    archive.bucket.iam_configuration.public_access_prevention = pap
    archive.bucket.iam_configuration.uniform_bucket_level_access_enabled = uniform
    with pytest.raises(AppError):
        with storage.staging(archive) as batch:
            batch.put("key", b"content", "application/pdf")
    archive.bucket.blob.assert_not_called()


def test_firestore_uses_create_and_conditional_update() -> None:
    store = FirestoreDocuments.__new__(FirestoreDocuments)
    store.collection = Mock()
    document = store.collection.document.return_value
    assert store.write_if_unchanged("test", None, {"version": 1})
    document.create.assert_called_once_with({"version": 1})
    document.get.return_value.to_dict.return_value = {"version": 1}
    document.update.side_effect = PreconditionFailed("stale snapshot")
    assert not store.write_if_unchanged("test", {"version": 1}, {"version": 2})
    assert document.update.call_args.kwargs["option"] is not None


def test_uncertain_write_preserves_object_for_safe_retry(
    store: MemoryDocuments, archive: FakeArchive, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(checkpoint.time, "sleep", lambda _: None)
        attempts = Mock(side_effect=TimeoutError())
        patch.setattr(store, "write_if_unchanged", attempts)
        with pytest.raises(AppError) as error:
            send_pdf()
        assert error.value.http_status == 503
        assert attempts.call_count == 3
    assert len(archive.data) == 1
    send_pdf()
    assert store.data["test"]["document_refs"] == [archive.reference(next(iter(archive.data)))]


def test_cleanup_only_removes_own_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files, "bucket", Mock())
    archive = storage.Archive()
    archive.bucket.iam_configuration.public_access_prevention = "enforced"
    archive.bucket.iam_configuration.uniform_bucket_level_access_enabled = True
    blob = archive.bucket.blob.return_value
    blob.generation = 9
    with pytest.raises(AppError):
        with storage.staging(archive) as batch:
            batch.put("first", b"data", "image/png")
            raise RuntimeError("failed second upload")
    blob.delete.assert_called_once_with(if_generation_match=9, timeout=15)
