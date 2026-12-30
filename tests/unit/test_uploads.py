from collections.abc import Iterator
from email.message import EmailMessage
from pathlib import Path

import pytest

from app.core.identity import Role, User
from app.core.settings import get_settings
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.store import get_store
from app.modules.intake import documents, eml, file_checks

AGENT = User(user_id="agent", role=Role.AGENT)
PDF = b"%PDF-1.4 invoice"


@pytest.fixture(autouse=True)
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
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


def test_an_email_with_everyday_extras_becomes_one_case() -> None:
    message = mail()
    message.add_attachment(PDF, maintype="application", subtype="pdf", filename="bill.pdf")
    message.add_attachment(b"notes", maintype="text", subtype="plain", filename="log.txt")
    message.add_attachment(b"BEGIN", maintype="text", subtype="calendar", filename="i.ics")
    message.add_attachment(mail("earlier mail"))
    raw = message.as_bytes()
    case = eml.create_from_eml("m.eml", raw)
    assert case.sender == "a@b.test" and case.skipped_files == ["i.ics"]
    assert [Path(p).suffix for p in case.files] == [".eml", ".pdf", ".txt"]
    assert files.read(case.case_id, "original.eml") == raw
    assert eml.create_from_eml("m.eml", raw).case_id == case.case_id
    assert [e["action"] for e in get_store().history(case.case_id)] == [
        "case_created", "attachments_received", "attachments_skipped", "duplicate_intake"
    ]
    assert get_store().history(case.case_id)[2]["count"] == 1


@pytest.mark.parametrize(
    ("message", "subject", "length"),
    [(mail(subject=""), "(no subject)", 20), (mail("x" * 30000), "Charge", 20000)],
)
def test_blank_subjects_and_long_threads_are_accepted(
    message: EmailMessage, subject: str, length: int
) -> None:
    case = eml.create_from_eml("m.eml", message.as_bytes())
    assert case.subject == subject and len(case.body) == length


def test_an_html_only_email_is_read_without_its_tags() -> None:
    message = mail()
    message.set_content("<style>p{}</style><p>Refund &amp; reply</p>", subtype="html")
    assert eml.create_from_eml("m.eml", message.as_bytes()).body == "Refund & reply"


def test_adding_a_file_resets_the_case() -> None:
    case = eml.create_from_eml("m.eml", mail().as_bytes())
    get_store().write(case.case_id, {"status": "READY_FOR_REVIEW"})
    documents.add_document(case.case_id, AGENT, "photo.png", b"\x89PNG data")
    saved = get_store().get(case.case_id)
    assert saved and saved["status"] == "RECEIVED" and saved["version"] == 2
    assert saved["image_refs"] == [saved["files"][-1]]
    events = get_store().history(case.case_id)
    assert [e["action"] for e in events[-2:]] == ["file_uploaded", "status_changed"]
    assert events[-2]["initiated_by"] == "agent"
    assert events[-1]["previous_status"] == "READY_FOR_REVIEW"


@pytest.mark.parametrize(
    ("name", "data"),
    [("a.exe", b"MZ"), ("a.pdf", b"not a pdf"), ("a.pdf", PDF + b"x" * file_checks.MAX_BYTES)],
)
def test_wrong_or_oversized_files_are_refused(name: str, data: bytes) -> None:
    with pytest.raises(AppError):
        documents.add_document("c1", AGENT, name, data)


@pytest.mark.parametrize("change", [{"status": "APPROVED"}, {"assigned_to": "someone"}])
def test_decided_or_someone_elses_case_takes_no_file(change: dict[str, str]) -> None:
    case = eml.create_from_eml("m.eml", mail().as_bytes())
    get_store().write(case.case_id, change)
    officer = User(user_id="officer", role=Role.OFFICER)
    with pytest.raises(AppError):
        documents.add_document(case.case_id, officer, "a.pdf", PDF)


def test_the_real_file_names_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    message = EmailMessage()
    message["From"], message["Subject"] = "a@example.test", "Charged twice"
    message.set_content("See the statement.")
    message.add_attachment(b"%PDF-1", maintype="application", subtype="pdf", filename="bank.pdf")
    case = eml.create_from_eml("mail.eml", message.as_bytes())
    assert list(case.file_names.values()) == ["bank.pdf"]

    documents.add_document(case.case_id, AGENT, "receipt.txt", b"paid")
    saved = get_store().get(case.case_id)
    assert saved is not None
    assert sorted(saved["file_names"].values()) == ["bank.pdf", "receipt.txt"]


def with_files(count: int) -> bytes:
    message = mail()
    for index in range(count):
        data = PDF + bytes([index])
        message.add_attachment(data, maintype="application", subtype="pdf", filename=f"{index}.pdf")
    return message.as_bytes()


def test_ten_attachments_are_kept() -> None:
    case = eml.create_from_eml("m.eml", with_files(10))
    assert len(case.files) == 11  # the email itself plus ten


def test_more_than_ten_attachments_are_refused_with_the_reason() -> None:
    with pytest.raises(AppError, match="at most 10 attachments. This one has 11"):
        eml.create_from_eml("m.eml", with_files(11))
    assert not get_store().count(None, ["RECEIVED", "SUPPRESSED"])


def test_an_email_marked_as_an_automatic_reply_is_set_aside() -> None:
    message = mail("I am away until Monday.", "Away")
    message["Auto-Submitted"] = "auto-replied"
    assert eml.create_from_eml("away.eml", message.as_bytes()).status == "SUPPRESSED"
    message.set_content("I am away. This is fraud.")
    assert eml.create_from_eml("risk.eml", message.as_bytes()).status == "RECEIVED"


def test_attachment_text_is_shown_straight_after_upload() -> None:
    message = mail()
    message.add_attachment("Account number is 123456789012", filename="note.txt")
    broken = b"%PDF-broken"
    message.add_attachment(broken, maintype="application", subtype="pdf", filename="x.pdf")
    case = eml.create_from_eml("m.eml", message.as_bytes())
    saved = get_store().get(case.case_id)
    assert saved is not None
    note, broken = saved["extracted_attachments"]
    assert note["text"].strip() == "Account number is ****" and not note["notice"]
    assert not broken["text"] and "could not be read" in broken["notice"]
