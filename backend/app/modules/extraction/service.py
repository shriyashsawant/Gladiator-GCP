"""Turns a case's stored files into masked text. No OCR and no model call."""

import re
from collections.abc import Iterator
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
from typing import cast
from zipfile import ZipFile

from pypdf import PdfReader
from unstructured.partition.docx import partition_docx
from unstructured.partition.html import partition_html
from unstructured.partition.text import partition_text

from app.core.masking import mask
from app.modules.cases import files
from app.modules.cases.service import find
from app.modules.extraction.schemas import Extraction, TextElement

PREVIEW_LENGTH = 20_000  # keeps a case well under Firestore's size limit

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
    # A Word file is a zip. Check its real size before reading it.
    with ZipFile(BytesIO(data)) as document:
        if sum(part.file_size for part in document.infolist()) > 50 * 1024 * 1024:
            raise ValueError("Document too large to expand")
    elements = partition_docx(file=BytesIO(data), infer_table_structure=False)
    return [(None, str(e)) for e in elements]


def read_pdf(data: bytes) -> Pages:
    # pypdf reads the selectable text. A scanned page has none, so a person will read it.
    pages: Pages = []
    for number, page in enumerate(PdfReader(BytesIO(data)).pages, start=1):
        pages.append((number, page.extract_text().strip()))  # keeps the lines of a statement
    return pages


READERS = {".txt": read_text, ".eml": read_email, ".docx": read_word, ".pdf": read_pdf}


# ---- Check and mask the text ----


def _checked(name: str, pages: Pages) -> tuple[list[TextElement], list[str]]:
    """(masked text, reasons a person must look)."""
    problems = []
    if not any(text.strip() for _, text in pages):
        problems.append(f"{name} has no readable text")
    elif any(page and not text.strip() for page, text in pages):
        problems.append(f"{name} has pages without readable text")
    if INSTRUCTIONS.search(" ".join(" ".join(text.split()) for _, text in pages)):
        problems.append(f"{name} contains instructions aimed at the AI")
    elements = [TextElement(source_id=name, page=n, text=mask(t)) for n, t in pages if t.strip()]
    return elements, problems


# ---- Read one file ----


def _read_source(name: str, data: bytes) -> tuple[list[TextElement], list[str]]:
    try:
        pages = READERS[Path(name).suffix.lower()](data)
    except Exception:  # damaged or unknown file
        return [], [f"{name} could not be read"]
    return _checked(name, pages)


def _read_file(case_id: str, path: str) -> tuple[list[TextElement], list[str]]:
    name = Path(path).name
    data = files.read(case_id, name)  # a storage failure is raised, not hidden
    return _read_source(name, data)


def previews(documents: dict[str, bytes]) -> list[dict[str, str]]:
    """Each attachment's masked text, so the case page can show it straight after upload."""
    found = []
    for name, data in documents.items():
        if name.endswith(files.IMAGES):
            continue
        elements, problems = _read_source(name, data)
        text = "\n".join(element.text for element in elements)
        if len(text) > PREVIEW_LENGTH:
            problems.append("Only the start is shown")
        notice = ". ".join(problems)
        found.append({"name": name, "text": text[:PREVIEW_LENGTH], "notice": notice})
    return found


# ---- Read the whole case ----


def extract(case_id: str) -> Extraction:
    case = find(case_id)
    paths = case.get("files") or [files.path_of(case_id, "message.txt")]
    # Images are kept for a person to look at, never read.
    images = [path for path in paths if Path(path).suffix.lower() in files.IMAGES]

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
