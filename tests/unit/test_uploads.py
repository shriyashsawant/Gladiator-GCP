from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.core.identity import Role, User, issue_token
from app.core.settings import get_settings
from app.errors.domain import AppError
from app.main import app
from app.modules.cases import files
from app.modules.cases.store import get_store
from app.modules.intake import uploads

AGENT = User(user_id="agent", role=Role.AGENT)
PDF = b"%PDF-1.4 invoice"


@pytest.fixture(autouse=True)
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()
    get_store.cache_clear()
    yield
    get_settings.cache_clear()
    get_store.cache_clear()


def mail(body: str = "I was charged twice.", subject: str = "Charge") -> EmailMessage:
    message = EmailMessage()
    message["From"] = "A Customer <a@b.test>"
    message["Subject"] = subject
    message.set_content(body)
    return message


def post_email(data: bytes) -> Response:
    token = issue_token(AGENT, get_settings())
    return TestClient(app).post(
        "/api/cases/eml", files={"file": ("m.eml", data, "message/rfc822")},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_oversized_eml_returns_a_size_error(tmp_path: Path) -> None:
    response = post_email(b"x" * (uploads.MAX_BYTES + 1))
    assert response.status_code == 413
    assert response.json()["code"] == "FILE_TOO_LARGE"
    assert response.json()["message"] == "The file exceeds the 10 MB upload limit."
    assert not get_store().cases(["case_id"], None)
    assert not (tmp_path / "cases").exists()


@pytest.mark.parametrize("extension", ["pdf", "bin"])
def test_too_many_attachments_returns_a_count_error(tmp_path: Path, extension: str) -> None:
    message = mail()
    for index in range(6):
        # Count each attachment before checking the type or merging copies with identical bytes.
        message.add_attachment(
            PDF, maintype="application", subtype="octet-stream", filename=f"{index}.{extension}",
        )
    response = post_email(message.as_bytes())
    assert response.status_code == 422
    assert response.json()["message"] == "The email exceeds the limit of 5 attachments."
    assert not get_store().cases(["case_id"], None)
    assert not (tmp_path / "cases").exists()


def test_eml_with_exactly_five_attachments_is_accepted() -> None:
    message = mail()
    message.add_alternative("<p>I was charged twice.</p>", subtype="html")
    for index in range(5):
        message.add_attachment(
            PDF + bytes([index]), maintype="application", subtype="pdf", filename=f"{index}.pdf",
        )
    response = post_email(message.as_bytes())
    assert response.status_code == 201
    assert len(response.json()["files"]) == 6  # the original email plus five attachments


def test_an_email_with_everyday_extras_becomes_one_case() -> None:
    message = mail()
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="bill.pdf")
    message.add_attachment(b"notes", maintype="text", subtype="plain", filename="log.txt")
    message.add_attachment(b"BEGIN", maintype="text", subtype="calendar", filename="i.ics")
    message.add_attachment(mail("earlier mail"))
    raw = message.as_bytes()
    case = uploads.create_from_eml("m.eml", raw)
    assert case.sender == "a@b.test" and case.skipped_files == ["i.ics"]
    assert [Path(p).suffix for p in case.files] == [".eml", ".pdf", ".txt"]
    assert files.read(case.case_id, "original.eml") == raw
    assert uploads.create_from_eml("m.eml", raw).case_id == case.case_id


@pytest.mark.parametrize(
    ("message", "subject", "length"),
    [(mail(subject=""), "(no subject)", 20), (mail("x" * 30000), "Charge", 20000)],
)
def test_blank_subjects_and_long_threads_are_accepted(
    message: EmailMessage, subject: str, length: int
) -> None:
    case = uploads.create_from_eml("m.eml", message.as_bytes())
    assert case.subject == subject and len(case.body) == length


def test_an_html_only_email_is_read_without_its_tags() -> None:
    message = mail()
    message.set_content("<style>p{}</style><p>Refund &amp; reply</p>", subtype="html")
    assert uploads.create_from_eml("m.eml", message.as_bytes()).body == "Refund & reply"


def test_adding_a_file_resets_the_case() -> None:
    case = uploads.create_from_eml("m.eml", mail().as_bytes())
    get_store().write(case.case_id, {"status": "READY_FOR_REVIEW"})
    uploads.add_document(case.case_id, AGENT, "photo.png", b"\x89PNG data")
    saved = get_store().get(case.case_id)
    assert saved and saved["status"] == "RECEIVED" and saved["version"] == 2
    assert saved["image_refs"] == [saved["files"][-1]]


@pytest.mark.parametrize(
    ("name", "data"),
    [("a.exe", b"MZ"), ("a.pdf", b"not a pdf"), ("a.pdf", PDF + b"x" * uploads.MAX_BYTES)],
)
def test_wrong_or_oversized_files_are_refused(name: str, data: bytes) -> None:
    with pytest.raises(AppError):
        uploads.add_document("c1", AGENT, name, data)


@pytest.mark.parametrize("change", [{"status": "APPROVED"}, {"assigned_to": "someone"}])
def test_decided_or_someone_elses_case_takes_no_file(change: dict[str, str]) -> None:
    case = uploads.create_from_eml("m.eml", mail().as_bytes())
    get_store().write(case.case_id, change)
    officer = User(user_id="officer", role=Role.OFFICER)
    with pytest.raises(AppError):
        uploads.add_document(case.case_id, officer, "a.pdf", PDF)


def test_replay_ignores_filename_but_keeps_new_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    message = mail()
    message["Message-ID"] = "<receipt@shop.test>"
    raw = message.as_bytes()
    first = uploads.create_from_eml("one.eml", raw)
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="proof.pdf")
    changed = uploads.create_from_eml("one.eml", message.as_bytes())
    assert changed.case_id != first.case_id
    monkeypatch.setattr(files, "save", lambda *_: pytest.fail("rewrote original"))
    assert uploads.create_from_eml("renamed.eml", raw) == first


def test_auto_reply_header_needs_supporting_evidence() -> None:
    message = mail("I am on leave until Monday.", "Away")
    message["Auto-Submitted"] = "auto-replied"
    assert uploads.create_from_eml("away.eml", message.as_bytes()).status == "SUPPRESSED"
    message.set_content("I am away. Please cancel my order.")
    assert uploads.create_from_eml("request.eml", message.as_bytes()).status == "RECEIVED"


def test_automatic_subject_with_evidence_stays_visible() -> None:
    message = mail("I am away.", "Automatic reply: away")
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="proof.pdf")
    assert uploads.create_from_eml("proof.eml", message.as_bytes()).status == "RECEIVED"


@pytest.mark.parametrize(
    ("action", "status", "body", "expected"),
    [
        ("failed", "5.1.1", "Delivery failed.", "SUPPRESSED"),
        ("delayed", "4.2.0", "Delivery delayed.", "RECEIVED"),
        ("failed", "2.0.0", "Delivery failed.", "RECEIVED"),
        ("failed", "5.1.1", "Please investigate my refund.", "RECEIVED"),
    ],
)
def test_delivery_report_checks_failure_and_customer_request(
    action: str, status: str, body: str, expected: str,
) -> None:
    raw = f"""From: Mailer-Daemon <mailer-daemon@shop.test>
Subject: Delivery failure
MIME-Version: 1.0
Content-Type: multipart/report; report-type=delivery-status; boundary=report

--report
Content-Type: text/plain

{body}
--report
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.shop.test

Final-Recipient: rfc822; unknown@shop.test
Action: {action}
Status: {status}

--report--
""".encode()
    case = uploads.create_from_eml("report.eml", raw)
    assert case.status == expected


def test_plain_bounce_needs_automated_delivery_diagnostics() -> None:
    message = mail("Delivery failed.", "Undeliverable")
    message.replace_header("From", "postmaster@shop.test")
    message["Auto-Submitted"] = "auto-generated"
    assert uploads.create_from_eml("missing.eml", message.as_bytes()).status == "RECEIVED"
    message.set_content("550 5.1.1 Unknown mailbox\nReporting-MTA: dns; mx.shop.test")
    assert uploads.create_from_eml("bounce.eml", message.as_bytes()).status == "SUPPRESSED"


def test_explicit_human_header_and_truncated_mail_stay_visible() -> None:
    message = mail("Away", "Automatic reply: away")
    message["Auto-Submitted"] = "no"
    assert uploads.create_from_eml("human.eml", message.as_bytes()).status == "RECEIVED"
    del message["Auto-Submitted"]
    message.set_content("I am away. " + "x" * 20_000 + " Where is my refund?")
    assert uploads.create_from_eml("long.eml", message.as_bytes()).status == "RECEIVED"


def test_concurrent_eml_replays_share_one_case() -> None:
    store = get_store()
    message = mail()
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="receipt.pdf")
    raw = message.as_bytes()
    with ThreadPoolExecutor(max_workers=8) as pool:
        cases = list(pool.map(lambda _: uploads.create_from_eml("m.eml", raw), range(16)))
    assert all(case == cases[0] for case in cases)
    assert len(store.cases(["case_id"], None)) == 1
    assert files.read(cases[0].case_id, "original.eml") == raw
    assert files.read(cases[0].case_id, Path(cases[0].files[1]).name) == PDF
