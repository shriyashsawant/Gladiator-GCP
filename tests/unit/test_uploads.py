from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from upload_helpers import FakeArchive, auth, email, pdf, png

from app.core.identity import Role
from app.core.settings import Settings, get_settings
from app.main import app
from app.modules.cases.store import MemoryDocuments
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction
from app.modules.intake import router, uploads
from app.modules.workflow import checkpoint


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> FakeArchive:
    result = FakeArchive()
    monkeypatch.setattr(uploads, "get_archive", lambda: result)
    return result


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    result = MemoryDocuments()
    monkeypatch.setattr(uploads, "get_store", lambda: result)
    monkeypatch.setattr(checkpoint, "get_store", lambda: result)
    result.write("DSP-test", {"status": "READY_FOR_REVIEW", "version": 3, "checkpoint": "old",
                             "assigned_to": "officer", "locked_until": None})
    return result


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: Settings(jwt_secret="x" * 32)
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings)


DOC_URL = "/api/cases/DSP-test/documents"
EML_URL = "/api/cases/eml"


@pytest.mark.parametrize(("filename", "data", "kind", "field"), [
    ("evidence.pdf", pdf(), "application/pdf", "document_refs"),
    ("photo.png", png(), "image/png", "image_refs"),
])
def test_document_upload_and_replay(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    filename: str, data: bytes, kind: str, field: str,
) -> None:
    for _ in range(2):
        response = client.post(DOC_URL, headers=auth(), files={"file": (filename, data, kind)})
        assert response.status_code == 201, response.text
    case = store.data["DSP-test"]
    key, original = next(iter(archive.data.items()))
    assert case[field] == [archive.reference(key)]
    assert original == data
    assert filename not in key
    assert archive.calls == 1
    assert (case["status"], case["version"], case["checkpoint"]) == ("RECEIVED", 4, None)


def test_email_upload_and_replay(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = Extraction(elements=[], needs_human=True)
    monkeypatch.setattr(extraction, "extract", lambda _: found)
    message = email()
    message.add_attachment(pdf(), maintype="application", subtype="pdf", filename="evidence.pdf")
    message.add_attachment(png(), maintype="image", subtype="png", filename="photo.png")
    raw = message.as_bytes()
    request = {"file": ("inbox.eml", raw, "message/rfc822")}
    response = client.post(EML_URL, headers=auth(), files=request)
    assert response.status_code == 201, response.text
    case = response.json()
    saved = store.data[case["case_id"]]
    assert case["sender"] == "person@example.test"
    assert case["subject"] == "Card ****" and case["body"] == "Investigate account number ****."
    assert case["status"] == saved["status"] == "NEEDS_INFORMATION"
    assert saved["checkpoint"]
    assert case["image_refs"] and saved["document_refs"]
    assert archive.data[f"cases/{case['case_id']}/original.eml"] == raw
    assert len(saved["message_identifiers"]["message-id"]) == 1
    assert "private-message" not in str(saved)
    assert "original_eml_ref" not in case and "message_identifiers" not in case
    assert "original.eml" not in caplog.text + response.text
    assert "123456789" not in caplog.text + response.text
    assert client.post(EML_URL, headers=auth(), files=request).json() == case
    assert archive.calls == 3


@pytest.mark.parametrize(("url", "filename", "data", "kind"), [
    (DOC_URL, "run.exe", b"MZ", "application/octet-stream"),
    (DOC_URL, "renamed.pdf", png(), "application/pdf"),
    (DOC_URL, "corrupt.pdf", b"%PDF-1.7\nmissing page tree\n%%EOF", "application/pdf"),
    (DOC_URL, "claimed.pdf", pdf(), "image/png"),
    (DOC_URL, "truncated.png", png()[:28], "image/png"),
    (EML_URL, "broken.eml", b"From: a@example.test\n\nMissing subject", "message/rfc822"),
])
def test_invalid_file_never_reaches_storage(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    url: str, filename: str, data: bytes, kind: str,
) -> None:
    result = client.post(url, headers=auth(), files={"file": (filename, data, kind)})
    assert result.status_code == 422
    assert archive.calls == 0


def test_oversized_request(client: TestClient, store: MemoryDocuments, archive: FakeArchive,
                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(router, "MAX_BYTES", 64)
    result = client.post(DOC_URL, headers=auth(), files={"file": ("x.pdf", b"x" * 70_000)})
    assert result.status_code == 413
    assert archive.calls == 0


@pytest.mark.parametrize(("headers", "url", "status"), [
    ({}, DOC_URL, 401), ({}, EML_URL, 401),
    (auth(Role.ADMIN), DOC_URL, 403), (auth(Role.ADMIN), EML_URL, 403),
    (auth(user_id="other"), DOC_URL, 404),
    (auth(Role.AGENT, "agent"), DOC_URL, 404),
])
def test_upload_access(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    headers: dict[str, str], url: str, status: int,
) -> None:
    result = client.post(url, headers=headers, files={"file": ("test.pdf", pdf())})
    assert result.status_code == status
    assert archive.calls == 0


@pytest.mark.parametrize("status", ["APPROVED", "REJECTED"])
def test_decided_case_cannot_receive_document(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive, status: str,
) -> None:
    store.write("DSP-test", {"status": status})
    result = client.post(DOC_URL, headers=auth(), files={"file": ("test.pdf", pdf())})
    assert result.status_code == 409
    assert archive.calls == 0


@pytest.mark.parametrize("is_email", [False, True])
def test_storage_failure_has_no_case_side_effects(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    caplog: pytest.LogCaptureFixture, is_email: bool,
) -> None:
    before = dict(store.data)
    message = email()
    message.add_attachment(png(), maintype="image", subtype="png", filename="image.png")
    archive.fail_on = 2 if is_email else 1
    url, file = (EML_URL, ("mail.eml", message.as_bytes())) if is_email else (
        DOC_URL, ("test.pdf", pdf())
    )
    result = client.post(url, headers=auth(), files={"file": file})
    assert result.status_code == 503
    assert store.data == before
    assert not archive.data
    assert "synthetic secret from storage" not in result.text + caplog.text
    assert client.post(url, headers=auth(), files={"file": file}).status_code == 201


def test_rejected_attachment_is_never_archived_or_logged(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = email()
    message.add_attachment(pdf(), maintype="application", subtype="pdf", filename="ok.pdf")
    message.add_attachment(b"private-data", maintype="image", subtype="png", filename="bad.png")
    result = client.post(EML_URL, headers=auth(), files={"file": ("m.eml", message.as_bytes())})
    assert result.status_code == 422
    assert archive.calls == 0 and len(store.data) == 1
    for value in ("private-data", "private-message", "123456789", "bad.png"):
        assert value not in caplog.text + result.text
