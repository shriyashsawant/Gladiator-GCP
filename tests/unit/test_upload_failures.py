from email.message import EmailMessage
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from pypdf import PdfWriter

from app.core.identity import Role, User
from app.errors.domain import AppError
from app.modules.intake import documents, mail, uploads


def docx(extra: dict[str, str] | None = None) -> bytes:
    target = BytesIO()
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="'
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
            '"/></Types>'
        ))
        archive.writestr("_rels/.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="word/document.xml" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument"/></Relationships>'
        ))
        archive.writestr("word/document.xml", (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body/></w:document>'
        ))
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return target.getvalue()


def test_text_only_docx() -> None:
    assert documents.validate_document("sample.docx", None, docx()).extension == ".docx"


def test_pdf_with_embedded_file_is_rejected() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_attachment("nested.txt", b"synthetic note")
    target = BytesIO()
    writer.write(target)
    with pytest.raises(AppError) as error:
        documents.validate_document("nested.pdf", None, target.getvalue())
    assert error.value.http_status == 422


@pytest.mark.parametrize("extra", [
    {"word/vbaProject.bin": "unsupported"},
    {"word/media/image.png": "unsupported"},
    {"word/embeddings/package.xml": "<doc/>"},
    {"word/extra.xml": "<!DOCTYPE hidden><doc/>"},
    {"word/fields.xml": '<w:instrText xmlns:w="http://schemas.openxmlformats.org/'
                        'wordprocessingml/2006/main">field</w:instrText>'},
    {"../unsafe.xml": "<doc/>"},
    {"word/_rels/document.xml.rels": '<Relationships><Relationship TargetMode="External" '
                                    'Target="https://example.test"/></Relationships>'},
])
def test_reject_unsafe_docx(extra: dict[str, str]) -> None:
    with pytest.raises(AppError) as error:
        documents.validate_document("sample.docx", None, docx(extra))
    assert error.value.http_status == 422


def test_expanded_archive_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = docx({"word/extra.xml": "<doc>" + "x" * 10_000 + "</doc>"})
    monkeypatch.setattr(documents, "MAX_BYTES", len(raw) + 1)
    with pytest.raises(AppError) as error:
        documents.validate_document("sample.docx", None, raw)
    assert error.value.http_status == 413


@pytest.fixture
def message() -> EmailMessage:
    message = EmailMessage()
    message["From"] = "a@example.test"
    message["Subject"] = "Test"
    message.set_content("Synthetic customer text.")
    return message


@pytest.mark.parametrize(("kind", "name"), [("octet-stream", "run.exe"), ("pdf", "fake.pdf")])
def test_unsafe_attachment_rejects_whole_email(message: EmailMessage, kind: str, name: str) -> None:
    message.add_attachment(b"unsupported", maintype="application", subtype=kind, filename=name)
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 422


def test_attachment_count(message: EmailMessage) -> None:
    for count in range(6):
        message.add_attachment(docx(), maintype="application", subtype=(
            "vnd.openxmlformats-officedocument.wordprocessingml.document"
        ), filename=f"evidence-{count}.docx")
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 413


def test_corrupt_base64_attachment_is_rejected(message: EmailMessage) -> None:
    message.add_attachment(b"synthetic", maintype="image", subtype="png", filename="x.png")
    attachment = next(message.iter_attachments())
    attachment.set_payload("!!!!")
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 422


def test_email_size_and_decoded_attachment_limits(
    message: EmailMessage, monkeypatch: pytest.MonkeyPatch,
) -> None:
    message.add_attachment(docx(), maintype="application", subtype=(
        "vnd.openxmlformats-officedocument.wordprocessingml.document"
    ), filename="evidence.docx")
    raw = message.as_bytes()
    monkeypatch.setattr(mail, "MAX_BYTES", 100)
    with pytest.raises(AppError) as decoded:
        mail.parse_email("mail.eml", None, raw)
    assert decoded.value.http_status == 413
    monkeypatch.setattr(uploads, "MAX_BYTES", 64)
    monkeypatch.setattr(documents, "MAX_BYTES", 64)
    with pytest.raises(AppError) as oversized:
        uploads.upload_email(User(user_id="officer", role=Role.OFFICER),
                             "mail.eml", None, BytesIO(raw))
    assert oversized.value.http_status == 413


def test_html_only_email_uses_text_and_ignores_active_content() -> None:
    message = EmailMessage()
    message["From"] = "a@example.test"
    message["Subject"] = "Test"
    message.set_content("<script>private()</script><p>Help with my order</p>"
                        '<img src="https://example.test/tracker">', subtype="html")
    parsed = mail.parse_email("mail.eml", None, message.as_bytes())
    assert parsed.submission.body == "Help with my order"


def test_embedded_data_in_unused_html_alternative_is_rejected(message: EmailMessage) -> None:
    message.add_alternative('<img src="data:image/png;base64,AAAA">', subtype="html")
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 422


def test_many_mime_parts_are_bounded_during_parsing(message: EmailMessage) -> None:
    message.make_mixed()
    for _ in range(41):
        child = EmailMessage()
        child.set_content("extra")
        message.attach(child)
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 413


@pytest.mark.parametrize("disposition", ["inline", "unknown"])
def test_ambiguous_extra_body_is_rejected(message: EmailMessage, disposition: str) -> None:
    message.make_mixed()
    child = EmailMessage()
    child.set_content("second body")
    child["Content-Disposition"] = disposition
    message.attach(child)
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 422


def test_bad_quoted_printable_is_rejected(message: EmailMessage) -> None:
    message.replace_header("Content-Transfer-Encoding", "quoted-printable")
    message.set_payload("invalid=ZZ")
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes())
    assert error.value.http_status == 422


def test_excessive_mail_lines_are_rejected_before_parsing(message: EmailMessage) -> None:
    with pytest.raises(AppError) as error:
        mail.parse_email("mail.eml", None, message.as_bytes() + b"\n" * 200_001)
    assert error.value.http_status == 413
