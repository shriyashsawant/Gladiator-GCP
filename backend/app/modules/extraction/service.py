"""Turns a case's stored files into masked text. No OCR and no model call."""

import re
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from unstructured.partition.docx import partition_docx
from unstructured.partition.email import partition_email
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


def read_email(data: bytes) -> Pages:
    # Attachments are saved as their own files at upload, so they are not read twice.
    elements = partition_email(file=BytesIO(data), process_attachments=False)
    return [(None, str(e)) for e in elements]


def read_word(data: bytes) -> Pages:
    return [(None, str(e)) for e in partition_docx(file=BytesIO(data))]


def read_pdf(data: bytes) -> Pages:
    # pypdf reads the selectable text. A scanned page has none, so a person will read it.
    pages: Pages = []
    for number, page in enumerate(PdfReader(BytesIO(data)).pages, start=1):
        pages += [(number, str(e)) for e in partition_text(text=page.extract_text())]
    return pages


READERS = {".txt": read_text, ".eml": read_email, ".docx": read_word, ".pdf": read_pdf}


# ---- Read every file of the case ----


def extract(case_id: str) -> Extraction:
    case = get_store().get(case_id)
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such case.", 404)

    elements: list[TextElement] = []
    images: list[str] = []
    problems: list[str] = []

    for path in case.get("files") or [files.path_of(case_id, "message.txt")]:
        name = Path(path).name
        suffix = Path(path).suffix.lower()
        if suffix in IMAGES:
            images.append(path)
            continue

        data = files.read(case_id, name)  # a storage failure is raised, not hidden
        try:
            pages = READERS[suffix](data)
        except Exception:  # damaged or unknown file
            problems.append(f"{name} could not be read")
            continue

        if not pages:
            problems.append(f"{name} has no readable text")
        if any(INSTRUCTIONS.search(text) for _, text in pages):
            problems.append(f"{name} contains instructions aimed at the AI")
        elements += [TextElement(source_id=name, page=n, text=mask(text)) for n, text in pages]

    # Any problem sends the case to a person.
    return Extraction(
        elements=elements,
        needs_human=bool(problems),
        image_refs=images,
        reason="; ".join(problems) or None,
    )
