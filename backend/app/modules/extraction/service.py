"""Turns a case's stored files into masked text. No OCR and no model call."""

import re
from pathlib import Path

from app.core.masking import mask
from app.modules.cases import files
from app.modules.cases.service import find
from app.modules.extraction.readers import READERS, Pages
from app.modules.extraction.schemas import Extraction, TextElement

PREVIEW_LENGTH = 20_000  # keeps a case well under Firestore's size limit

# Text that tries to give the AI orders.
INSTRUCTIONS = re.compile(
    r"ignore (all |the )?(previous|above) instructions|refund immediately"
    r"|(show|reveal) your (system )?prompt|you are now",
    re.IGNORECASE,
)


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


def read_source(name: str, data: bytes) -> tuple[list[TextElement], list[str]]:
    try:
        pages = READERS[Path(name).suffix.lower()](data)
    except Exception:  # damaged or unknown file
        return [], [f"{name} could not be read"]
    return _checked(name, pages)


def _read_file(case_id: str, path: str) -> tuple[list[TextElement], list[str]]:
    name = Path(path).name
    data = files.read(case_id, name)  # a storage failure is raised, not hidden
    return read_source(name, data)


def previews(documents: dict[str, bytes]) -> list[dict[str, str]]:
    """Each attachment's masked text, so the case page can show it straight after upload."""
    found = []
    for name, data in documents.items():
        if name.endswith(files.IMAGES):
            continue
        elements, problems = read_source(name, data)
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
