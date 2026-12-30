"""One reader for each file type. Each gives back (page number, text) pairs."""

from collections.abc import Iterator
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from io import BytesIO
from typing import cast
from zipfile import ZipFile

from pypdf import PdfReader
from unstructured.partition.docx import partition_docx
from unstructured.partition.html import partition_html
from unstructured.partition.text import partition_text

Pages = list[tuple[int | None, str]]  # (page number, text)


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
