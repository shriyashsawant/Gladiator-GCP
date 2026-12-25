from pathlib import Path

import pytest

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.extraction import service
from app.modules.extraction.masking import mask
from app.modules.extraction.source import SourceFile


def test_extract_reads_sample_email_and_attachment() -> None:
    result = service.extract("DSP-00001")
    assert not result.needs_human
    assert result.reason is None
    assert {element.source_id for element in result.elements} == {
        "email-body", "SMP-00001-attachment-1"
    }
    assert "ORD-900001" in " ".join(element.text for element in result.elements)


def test_extract_reads_submitted_case_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("BUCKET", "")
    get_settings.cache_clear()
    try:
        files.save("case-1", "message.txt", b"Password: Secret123; order ORD-900001")
        result = service.extract("case-1")
    finally:
        get_settings.cache_clear()
    assert not result.needs_human
    assert "Secret123" not in result.elements[0].text
    assert "ORD-900001" in result.elements[0].text


def test_extract_holds_unreadable_attachment_and_keeps_image_reference() -> None:
    result = service.extract("DSP-00076")
    assert result.needs_human
    assert result.image_refs == ["ATT-00076-1"]
    assert result.reason and "manual review" in result.reason


def test_extract_masks_secrets_before_returning(monkeypatch: pytest.MonkeyPatch) -> None:
    source = SourceFile("body", "text", content=b"Password: Secret123; order ORD-900001")
    monkeypatch.setattr(service, "get_source", lambda _case_id: [source])
    result = service.extract("case-1")
    assert not result.needs_human
    assert "Secret123" not in result.elements[0].text
    assert "ORD-900001" in result.elements[0].text


def test_extract_rejects_unknown_case() -> None:
    with pytest.raises(AppError) as error:
        service.extract("DSP-UNKNOWN")
    assert error.value.code is ErrorCode.NOT_FOUND


def test_sensitive_values_are_removed_without_losing_case_facts() -> None:
    message = (
        "Asha at Acme paid INR 4,899 for ORD-900001. "
        "Password is Secret123!; API key: sk-abcdefghijklmnopqrstuvwxyz123456. "
        "Card 4111 1111 1111 1111, account number 123456789012, "
        "Aadhaar 2345 6789 0123, PAN ABCDE1234F, "
        "phone +91 98765 43210, email asha@example.com."
    )
    masked = mask(message)
    for value in (
        "Secret123!", "sk-abcdefghijklmnopqrstuvwxyz123456", "4111 1111 1111 1111",
        "123456789012", "2345 6789 0123", "ABCDE1234F", "+91 98765 43210",
        "asha@example.com",
    ):
        assert value not in masked
    for value in ("Asha", "Acme", "INR 4,899", "ORD-900001"):
        assert value in masked
    assert "[REDACTED CARD]" in masked
    assert "4111" not in masked


def test_partition_masks_before_returning_text() -> None:
    source = SourceFile("body", "text", content=b"Password: Secret123 and order ORD-900001")
    elements = service._partition(source)
    assert elements and "Secret123" not in elements[0].text
    assert "ORD-900001" in elements[0].text
