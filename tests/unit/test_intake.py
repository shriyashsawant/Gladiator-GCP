from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from upload_helpers import email, pdf, png

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.errors.domain import AppError
from app.main import app
from app.modules.cases import files
from app.modules.cases.schemas import CaseStatus, NewCase
from app.modules.cases.store import MemoryDocuments, get_store
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction, TextElement
from app.modules.intake import service
from app.modules.intake.storage import get_archive, staging
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, Priority
from app.modules.workflow import checkpoint
from app.modules.workflow import service as workflow

EMAIL = NewCase(sender="a@example.test", subject="Charged twice", body="Two debits.")


@pytest.fixture(autouse=True)
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    yield
    get_settings.cache_clear()
    get_store.cache_clear()


def test_the_same_email_twice_is_one_case() -> None:
    first = service.create_case(EMAIL)
    get_store().write(first.case_id, {"status": "READY_FOR_REVIEW"})
    again = service.create_case(EMAIL)
    assert again.case_id == first.case_id and again.status == CaseStatus.READY_FOR_REVIEW
    assert files.read(first.case_id, "message.txt") == b"Two debits."


@pytest.mark.parametrize(
    ("sender", "subject"),
    [("mailer-daemon@shop.test", "Undeliverable"), ("a@b.test", "Automatic reply: away")],
)
def test_bounces_and_auto_replies_need_no_answer(
    sender: str, subject: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(workflow, "process_locked", lambda *_: pytest.fail("ran a notice"))
    case = service.create_case(NewCase(sender=sender, subject=subject, body="x"))
    assert case.status == CaseStatus.SUPPRESSED and case.reasons


@pytest.mark.parametrize(
    "text",
    ["4111 1111 1111 1111", "account number is 123456789012", "A/c 1234567890"],
)
def test_card_and_account_numbers_are_masked(text: str) -> None:
    assert "****" in service.mask(text)


@pytest.mark.parametrize(
    "text",
    ["+91 98765 43210 9", "Orders 900001 900002 900003", "2026-12-01 and 2026-12-03"],
)
def test_other_numbers_are_kept(text: str) -> None:
    assert service.mask(text) == text


@pytest.mark.parametrize(("field", "value"), [("subject", "  "), ("sender", "secret-not-mail")])
def test_bad_input_is_refused_without_repeating_it(field: str, value: str) -> None:
    token = issue_token(User(user_id="agent", role=Role.AGENT), get_settings())
    response = TestClient(app).post(
        "/api/cases",
        json={**EMAIL.model_dump(), field: value},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422 and "secret" not in response.text


OFFICER = User(user_id="officer", role=Role.OFFICER)
CARD_EMAIL = NewCase(sender="person@example.test", subject="Order", body="Card 1234 5678 9012 3456")


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    documents = MemoryDocuments()
    monkeypatch.setattr(service, "get_store", lambda: documents)
    monkeypatch.setattr(checkpoint, "get_store", lambda: documents)
    return documents


def test_failed_manual_workflow_can_resume(
    store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def extract(case_id: str) -> Extraction:
        saved = store.data[case_id]
        assert saved["body"] == "Card ****"
        assert files.read(case_id, "message.txt") == CARD_EMAIL.body.encode()
        with pytest.raises(AppError) as running:
            service.create_case(CARD_EMAIL, user=OFFICER)
        assert running.value.http_status == 409
        text = TextElement(source_id="evidence", page=None, text="Extracted document text")
        return Extraction(elements=[text], needs_human=False)

    def fail(_: Extraction) -> Analysis:
        raise ValueError("private processing error")

    monkeypatch.setattr(extraction, "extract", extract)
    monkeypatch.setattr(triage, "analyze", fail)
    case = service.create_case(CARD_EMAIL, user=OFFICER)
    assert case.status == CaseStatus.RECEIVED and case.case_id in case.reasons[0]
    assert case.body == "Card ****"
    saved = store.data[case.case_id]
    assert saved["checkpoint"] and saved["locked_until"] is None
    assert service.create_case(CARD_EMAIL, user=OFFICER) == case

    monkeypatch.setattr(extraction, "extract", lambda _: pytest.fail("repeated extraction"))
    noise = Analysis(
        category=Category.NON_ACTIONABLE, dispute_type=None, priority=Priority.LOW,
        entities=[], missing_facts=[], summary="Synthetic noise", confidence=1, uncertain=False,
    )
    monkeypatch.setattr(triage, "analyze", lambda _: noise)
    assert workflow.process(case.case_id, OFFICER).status == CaseStatus.SUPPRESSED


def test_manual_submission_must_save_before_processing(
    store: MemoryDocuments, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(store, "write_if_unchanged", lambda *_: False)
    monkeypatch.setattr(workflow, "process_locked", lambda *_: pytest.fail("ran before save"))
    with pytest.raises(AppError) as refused:
        service.create_case(CARD_EMAIL, user=OFFICER)
    assert refused.value.http_status == 409 and not store.data


def test_uploads_use_the_case_file_and_download_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extraction, "extract", lambda _: Extraction(elements=[], needs_human=True))
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {issue_token(OFFICER, get_settings())}"}
    mail = email()
    photo = png()
    mail.add_attachment(photo, maintype="image", subtype="png", filename="photo.png")
    raw = mail.as_bytes()
    result = client.post("/api/cases/eml", files={"file": ("case.eml", raw)}, headers=headers)
    assert result.status_code == 201
    case_id = result.json()["case_id"]
    url = f"/api/cases/{case_id}"
    assert files.read(case_id, "original.eml") == raw
    image_ref, = result.json()["image_refs"]
    assert image_ref.startswith(f"cases/{case_id}/")
    path = f"{url}/files/{Path(image_ref).name}"
    assert client.get(path, headers=headers).content == photo
    agent = User(user_id="agent", role=Role.AGENT)
    other = {"Authorization": f"Bearer {issue_token(agent, get_settings())}"}
    assert client.get(path, headers=other).status_code == 403
    doc = pdf()
    request = {"file": ("evidence.pdf", doc, "application/pdf")}
    assert client.post(f"{url}/documents", files=request, headers=headers).status_code == 201
    saved = get_store().get(case_id)
    assert saved and saved["version"] == 2 and saved["checkpoint"] is None
    assert files.read(case_id, Path(saved["document_refs"][0]).name) == doc
    assert saved["locked_until"] is None and saved["image_refs"] == [image_ref]


def test_uploaded_automatic_reply_skips_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workflow, "process_locked", lambda *_: pytest.fail("ran a notice"))
    mail = email()
    mail.replace_header("Subject", "Automatic reply: away")
    raw = mail.as_bytes()
    headers = {"Authorization": f"Bearer {issue_token(OFFICER, get_settings())}"}
    response = TestClient(app).post(
        "/api/cases/eml", files={"file": ("mail.eml", raw)}, headers=headers,
    )
    assert response.status_code == 201 and response.json()["status"] == "SUPPRESSED"
    assert files.read(response.json()["case_id"], "original.eml") == raw


def test_concurrent_upload_cannot_reuse_an_unpublished_original() -> None:
    key = files.path_of("DSP-test", "original.eml")
    with staging(get_archive()) as first:
        first.put(key, b"original", "message/rfc822")
        with pytest.raises(AppError) as busy, staging(get_archive()) as second:
            second.put(key, b"original", "message/rfc822")
        assert busy.value.http_status == 409 and busy.value.retryable
        assert files.read("DSP-test", "original.eml") == b"original"
