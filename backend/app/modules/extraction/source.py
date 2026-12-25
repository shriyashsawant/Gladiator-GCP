"""Mock source files from the synthetic dataset, keyed by case ID.

Attachment fixture text is already extracted in the dataset. Real Cloud Storage
objects can use the same SourceFile contract with content bytes instead.
"""

import json
import os
from dataclasses import dataclass
from email.message import EmailMessage
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files

DEFAULT_DATASET = Path(__file__).resolve().parents[4] / "dataset"
DATASET = Path(os.environ.get("MOCK_DATASET_PATH", str(DEFAULT_DATASET)))
type CaseFixture = tuple[dict[str, Any], dict[str, Any] | None]


@dataclass(frozen=True)
class SourceFile:
    source_id: str
    kind: str
    content: bytes | None = None
    parsed_text: str | None = None
    needs_human: bool = False


# Read one dataset fixture from its JSONL file.
def _rows(name: str) -> list[dict[str, Any]]:
    with (DATASET / name).open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


# Link case IDs to sample emails and attachment text.
@lru_cache
def _fixtures() -> dict[str, CaseFixture]:
    samples = {row["fixture_id"]: row for row in _rows("pipeline_inputs.jsonl")}
    attachments = {row["fixture_id"]: row for row in _rows("unstructured_fixture_outputs.jsonl")}
    cases: dict[str, CaseFixture] = {}
    for row in _rows("expected_outcomes.jsonl"):
        sample_id = row["sample_id"]
        if sample_id in samples:
            cases.setdefault(row["case_id"], (samples[sample_id], attachments.get(sample_id)))
    return cases


# Read a submitted email from the configured case file store.
def _stored_source(case_id: str) -> SourceFile | None:
    try:
        data = files.read(case_id, "message.txt")
    except AppError as error:
        if error.code is not ErrorCode.NOT_FOUND:
            raise
        return None
    return SourceFile("email-body", "text", content=data)


# Build source files from storage or a synthetic fixture.
def get_source(case_id: str) -> list[SourceFile]:
    stored = _stored_source(case_id)
    if stored:
        return [stored]
    fixture = _fixtures().get(case_id)
    if fixture is None:
        raise AppError(ErrorCode.NOT_FOUND, f"Case {case_id} has no mock source.", 404)
    sample, attachment_text = fixture
    request = sample["app_request"]
    mail = EmailMessage()
    mail["Message-ID"] = request["message_id"]
    mail.set_content(request["sanitized_text"])
    sources = [SourceFile("email-body", "eml", content=mail.as_bytes())]
    for index, attachment in enumerate(request["attachments"], start=1):
        reference = attachment["attachment_ref"] or f"{sample['fixture_id']}-attachment-{index}"
        if attachment["image_present"]:
            sources.append(SourceFile(reference, "image"))
        if attachment_text and attachment_text.get("manual_review_required"):
            sources.append(SourceFile(reference, "unreadable", needs_human=True))
        elif attachment_text and attachment_text.get("text_elements"):
            sources.append(SourceFile(
                reference, "text", parsed_text=attachment_text["text_elements"]
            ))
    return sources
