"""Turns a case's stored files into masked text. No OCR and no model call."""

import re
from collections.abc import Iterator
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
from typing import cast

from pypdf import PdfReader
from unstructured.partition.docx import partition_docx
from unstructured.partition.html import partition_html
from unstructured.partition.text import partition_text

from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.store import get_store
from app.modules.extraction.masking import mask
from app.modules.extraction.schemas import Extraction, TextElement

IMAGES = (".png", ".jpg", ".jpeg", ".webp")  # kept for a person, never read
# Text that tries to give the AI orders.
INSTRUCTIONS = re.compile(
    r"ignore (all |the )?(previous|above) instructions|refund immediately"
    r"|(show|reveal) your (system )?prompt|you are now",
    re.IGNORECASE,
)

Pages = list[tuple[int | None, str]]  # (page number, text)


# ---- One reader for each file type ----
# Unstructured splits a file into "elements" (title, paragraph, list item). str() gives the text.


def read_text(data: bytes) -> Pages:
    return [(None, str(e)) for e in partition_text(text=data.decode("utf-8", errors="replace"))]


def _email_elements(part: EmailMessage) -> Iterator[object]:
    """Every piece of body text, including text after a photo and forwarded emails.

    An email is a tree of parts, for example: text, photo, forwarded email (which has its own text).
    A part that holds other parts is opened by calling this function again.
    """
    if part.is_multipart():
        children = cast(list[EmailMessage], part.get_payload())
        if part.get_content_type() == "multipart/alternative":  # the same text twice: take one
            plain = [c for c in children if c.get_content_type() == "text/plain"]
            children = plain or children[-1:]
        for child in children:
            yield from _email_elements(child)
    elif not part.get_filename():  # attachments are saved as their own files at upload
        if part.get_content_type() == "text/plain":
            yield from partition_text(text=part.get_content())
        elif part.get_content_type() == "text/html" and part.get_content().strip():
            yield from partition_html(text=part.get_content())


def read_email(data: bytes) -> Pages:
    message = BytesParser(policy=policy.default).parsebytes(data)
    return [(None, str(e)) for e in _email_elements(message)]


def read_word(data: bytes) -> Pages:
    return [(None, str(e)) for e in partition_docx(file=BytesIO(data))]


def read_pdf(data: bytes) -> Pages:
    # pypdf reads the selectable text. A scanned page has none, so a person will read it.
    pages: Pages = []
    for number, page in enumerate(PdfReader(BytesIO(data)).pages, start=1):
        pages += [(number, str(e)) for e in partition_text(text=page.extract_text())]
    return pages


READERS = {".txt": read_text, ".eml": read_email, ".docx": read_word, ".pdf": read_pdf}


# ---- Check and mask the text ----


def _checked(name: str, pages: Pages) -> tuple[list[TextElement], list[str]]:
    """(masked text, reasons a person must look)."""
    problems = []
    if not pages:
        problems.append(f"{name} has no readable text")
    if any(INSTRUCTIONS.search(text) for _, text in pages):
        problems.append(f"{name} contains instructions aimed at the AI")
    return [TextElement(source_id=name, page=n, text=mask(t)) for n, t in pages], problems


# ---- Read one file ----


def _read_file(case_id: str, path: str) -> tuple[list[TextElement], list[str]]:
    name = Path(path).name
    data = files.read(case_id, name)  # a storage failure is raised, not hidden
    try:
        pages = READERS[Path(path).suffix.lower()](data)
    except Exception:  # damaged or unknown file
        return [], [f"{name} could not be read"]
    return _checked(name, pages)


# ---- Read the whole case ----


def extract(case_id: str) -> Extraction:
    case = get_store().get(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)

    paths = case.get("files") or [files.path_of(case_id, "message.txt")]
    images = [path for path in paths if Path(path).suffix.lower() in IMAGES]

    # Each result is (masked text, problems). The subject often says what the body does not.
    results = []
    if case.get("subject"):
        results.append(_checked("subject", [(None, case["subject"])]))
    results += [_read_file(case_id, path) for path in paths if path not in images]

    elements = [element for found, _ in results for element in found]
    problems = [problem for _, issues in results for problem in issues]

    # Any problem sends the case to a person.
    return Extraction(
        elements=elements,
        needs_human=bool(problems),
        image_refs=images,
        reason="; ".join(problems) or None,
    )
