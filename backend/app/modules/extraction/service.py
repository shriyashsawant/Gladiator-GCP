"""Read a case's sources and return masked text for the workflow."""

from collections.abc import Iterable
from io import BytesIO

from unstructured.documents.elements import Element

from app.modules.extraction.masking import mask
from app.modules.extraction.schemas import Extraction, TextElement
from app.modules.extraction.source import SourceFile, get_source


# Convert parsed chunks once, preserving their source and page.
def _elements(
    source_id: str, chunks: Iterable[Element], page: int | None = None
) -> list[TextElement]:
    result = []
    for chunk in chunks:
        text = str(chunk).strip()
        if text:
            number = page if page is not None else getattr(chunk.metadata, "page_number", None)
            result.append(TextElement(source_id=source_id, page=number, text=mask(text)))
    return result


# Read selectable PDF text page by page.
def _pdf(source: SourceFile) -> list[TextElement]:
    from pypdf import PdfReader
    from unstructured.partition.text import partition_text

    reader = PdfReader(BytesIO(source.content or b""))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF")
    elements = []
    for page_number, page in enumerate(reader.pages, start=1):
        chunks = partition_text(text=page.extract_text() or "")
        elements.extend(_elements(source.source_id, chunks, page_number))
    return elements


# Parse each supported source into masked text elements.
def _partition(source: SourceFile) -> list[TextElement]:
    if source.parsed_text is not None or source.kind == "text":
        from unstructured.partition.text import partition_text

        text = source.parsed_text
        if text is None:
            text = (source.content or b"").decode("utf-8")
        return _elements(source.source_id, partition_text(text=text))
    if source.kind == "pdf":
        return _pdf(source)
    content = BytesIO(source.content or b"")
    if source.kind == "eml":
        from unstructured.partition.email import partition_email

        chunks = partition_email(file=content)
    elif source.kind == "docx":
        from unstructured.partition.docx import partition_docx

        chunks = partition_docx(file=content)
    else:
        raise ValueError(f"Unsupported source type: {source.kind}")
    return _elements(source.source_id, chunks)


# Collect readable text and flag sources needing a person.
def extract(case_id: str) -> Extraction:
    sources = get_source(case_id)
    elements: list[TextElement] = []
    images: list[str] = []
    problems: list[str] = []
    for source in sources:
        if source.kind == "image":
            images.append(source.source_id)
        elif source.needs_human:
            problems.append(f"{source.source_id} needs manual review")
        else:
            try:
                elements.extend(_partition(source))
            except (UnicodeError, ValueError, OSError):
                problems.append(f"{source.source_id} could not be read")
    if not elements:
        problems.append("No readable text was found")
    return Extraction(
        elements=elements,
        needs_human=bool(problems),
        image_refs=images,
        reason="; ".join(problems) if problems else None,
    )
