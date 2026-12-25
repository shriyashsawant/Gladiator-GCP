"""Exercise the upload and retry APIs with real LangGraph checkpoints."""

from io import BytesIO
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from upload_helpers import FakeArchive, auth, email, png

from app.core.identity import Role, User
from app.core.settings import Settings, get_settings
from app.errors.domain import AppError, not_built
from app.main import app
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseStatus
from app.modules.cases.store import MemoryDocuments
from app.modules.decisions import service as decisions
from app.modules.decisions.schemas import Recommendation
from app.modules.drafts import service as drafts
from app.modules.extraction import service as extraction
from app.modules.extraction.schemas import Extraction, TextElement
from app.modules.intake import uploads
from app.modules.retrieval import service as retrieval
from app.modules.retrieval.schemas import MatchStatus, SopSearchResult
from app.modules.triage import service as triage
from app.modules.triage.schemas import Analysis, Category, Priority
from app.modules.workflow import checkpoint

URL = "/api/cases/eml"
FILES = {"file": ("case.eml", email().as_bytes(), "message/rfc822")}
OFFICER = User(user_id="officer", role=Role.OFFICER)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = Settings(jwt_secret="x" * 32)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    return TestClient(app)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryDocuments:
    documents = MemoryDocuments()
    monkeypatch.setattr(uploads, "get_store", lambda: documents)
    monkeypatch.setattr(checkpoint, "get_store", lambda: documents)
    return documents


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> FakeArchive:
    bucket = FakeArchive()
    monkeypatch.setattr(uploads, "get_archive", lambda: bucket)
    return bucket


@pytest.fixture
def analyze(monkeypatch: pytest.MonkeyPatch) -> Mock:
    result = Analysis(
        category=Category.DISPUTE, dispute_type=None, priority=Priority.LOW, entities=[],
        missing_facts=[], summary="Synthetic dispute", confidence=1, uncertain=False,
        reasons=["Review evidence"],
    )
    mock = Mock(return_value=result)
    monkeypatch.setattr(triage, "analyze", mock)
    match = SopSearchResult(status=MatchStatus.MATCHED, hits=[])
    monkeypatch.setattr(retrieval, "search", lambda _: match)
    ready = Recommendation(
        status=CaseStatus.READY_FOR_REVIEW, action_code="share", reason="Ready", source_ids=[],
    )
    monkeypatch.setattr(decisions, "recommend", lambda *_: ready)
    monkeypatch.setattr(drafts, "write_draft", lambda *_: pytest.fail("drafted before review"))
    monkeypatch.setattr(cases, "save_decision", lambda *_: pytest.fail("automatic decision"))
    return mock


def image_reader(store: MemoryDocuments, archive: FakeArchive, raw: bytes) -> Mock:
    def extract(case_id: str) -> Extraction:
        saved = store.data[case_id]
        assert saved["status"] == "RECEIVED" and saved["uploaded_image_refs"]
        assert archive.data[f"cases/{case_id}/original.eml"] == raw and archive.calls == 2
        with pytest.raises(AppError) as busy:
            uploads.upload_email(OFFICER, "case.eml", None, BytesIO(raw))
        assert busy.value.http_status == 409
        text = TextElement(source_id="doc", page=1, text="private document text")
        return Extraction(elements=[text], needs_human=False)

    return Mock(side_effect=extract)


def test_saved_image_dispute_runs_once_and_pauses_for_review(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    analyze: Mock, monkeypatch: pytest.MonkeyPatch,
) -> None:
    message = email()
    message.add_attachment(png(), maintype="image", subtype="png", filename="photo.png")
    raw = message.as_bytes()
    files = {"file": ("case.eml", raw, "message/rfc822")}
    reader = image_reader(store, archive, raw)
    monkeypatch.setattr(extraction, "extract", reader)
    response = client.post(URL, files=files, headers=auth())
    assert response.status_code == 201
    case = response.json()
    saved = store.data[case["case_id"]]
    assert case["status"] == saved["status"] == "READY_FOR_REVIEW"
    assert saved["checkpoint"] and saved["draft"] is None
    assert case["reasons"] == ["Review evidence"] and "private document text" not in response.text
    refs = saved["uploaded_image_refs"]
    assert analyze.call_args.args[0].image_refs == case["image_refs"] == refs
    assert client.post(URL, files=files, headers=auth()).json() == case
    assert client.post(f"/api/cases/{case['case_id']}/process", headers=auth()).status_code == 409
    reader.assert_called_once_with(case["case_id"])
    analyze.assert_called_once()


def check_retry_access(client: TestClient, path: str) -> None:
    assert client.post(path).status_code == 401
    assert client.post(path, headers=auth(Role.ADMIN)).status_code == 403
    for headers in (auth(user_id="other"), auth(Role.AGENT, "agent")):
        denied = client.post(path, headers=headers)
        missing = client.post("/api/cases/absent/process", headers=headers)
        assert denied.status_code == missing.status_code == 404
        assert denied.json()["message"] == missing.json()["message"]


def test_failed_run_resumes_only_on_authorized_retry(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive, analyze: Mock,
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    reader = Mock(return_value=Extraction(elements=[], needs_human=False))
    monkeypatch.setattr(extraction, "extract", reader)
    failure = ValueError("synthetic private details")
    search = Mock(side_effect=[failure, SopSearchResult(status=MatchStatus.MATCHED, hits=[])])
    monkeypatch.setattr(retrieval, "search", search)
    held = Recommendation(
        status=CaseStatus.ESCALATE, action_code=None, reason="Escalate", source_ids=[],
    )
    monkeypatch.setattr(decisions, "recommend", lambda *_: held)
    response = client.post(URL, files=FILES, headers=auth())
    assert response.status_code == 201
    case = response.json()
    path = f"/api/cases/{case['case_id']}/process"
    assert case["status"] == "RECEIVED" and path in case["reasons"][0]
    assert store.data[case["case_id"]]["checkpoint"] and len(archive.data) == 1
    assert str(failure) not in response.text + caplog.text
    assert client.post(URL, files=FILES, headers=auth()).json() == case
    check_retry_access(client, path)
    search.assert_called_once()
    assert client.post(path, headers=auth()).json()["status"] == "ESCALATE"
    assert store.data[case["case_id"]]["status"] == "ESCALATE"
    reader.assert_called_once()
    analyze.assert_called_once()
    assert search.call_count == 2


def test_agent_retries_failure_before_first_checkpoint(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = Extraction(elements=[], needs_human=True)
    reader = Mock(side_effect=[not_built("EDM-04"), found])
    monkeypatch.setattr(extraction, "extract", reader)
    headers = auth(Role.AGENT, "agent")
    response = client.post(URL, files=FILES, headers=headers)
    assert response.status_code == 201 and "EDM-04" not in response.text
    case = response.json()
    key = case["case_id"]
    path = f"/api/cases/{key}/process"
    assert case["status"] == "RECEIVED" and path in case["reasons"][0]
    assert not store.data[key].get("checkpoint") and archive.calls == 1
    assert client.post(URL, files=FILES, headers=headers).json() == case
    assert client.post(path, headers=auth()).status_code == 404
    reader.assert_called_once_with(key)
    assert client.post(path, headers=headers).json()["status"] == "NEEDS_INFORMATION"
    assert store.data[key]["checkpoint"] and reader.call_count == 2
    assert client.post(URL, files=FILES, headers=headers).json()["status"] == "NEEDS_INFORMATION"
    assert reader.call_count == 2 and archive.calls == 1


@pytest.mark.parametrize("failure", ["storage", "write", "conflict", "unauthorized", "forbidden"])
def test_no_processing_without_an_authorized_save(
    client: TestClient, store: MemoryDocuments, archive: FakeArchive,
    monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    run = Mock()
    monkeypatch.setattr(uploads.workflow, "process_locked", run)
    if failure == "storage":
        archive.fail_on = 1
    elif failure == "write":
        monkeypatch.setattr(store, "write_if_unchanged", Mock(side_effect=ValueError()))
    elif failure == "conflict":
        monkeypatch.setattr(store, "write_if_unchanged", Mock(return_value=False))
    headers = {"unauthorized": {}, "forbidden": auth(Role.ADMIN)}.get(failure, auth())
    codes = {"unauthorized": 401, "forbidden": 403, "storage": 503, "write": 503, "conflict": 409}
    assert client.post(URL, files=FILES, headers=headers).status_code == codes[failure]
    run.assert_not_called()
    assert not store.data and not archive.data
