"""Reads the SOPs, policies and past cases, and cuts them into passages.

A file is read from the bucket, or from the repository's `dataset/` folder when there is no bucket.
The documents are PDFs. The bucket has the same folders as `dataset/rag/`, plus `rules/`.
"""

import io
import json
import unicodedata
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from app.core.settings import get_settings
from app.modules.cases import files

# The headings that are searched. The others (audit, privacy, tags) read the same in every SOP.
SOP_HEADINGS = (
    "Purpose and applicability",
    "Procedure",
    "Required evidence",
    "Recommended outcome",
    "Escalation",
)
POLICY_HEADINGS = (
    "Scope",
    "What we promise",
    "What we need from you",
    "How long it takes",
    "How we decide",
    "Not covered",
)
OTHER_HEADINGS = (
    "Privacy, security and approval controls",
    "Audit record",
    "Retrieval tags",
    "If you disagree",
)

GENERAL = "GENERAL_QUERY"  # marks the SOPs that are about no kind of dispute

# One passage: (id, text to search, where it came from)
Passage = tuple[str, str, dict[str, Any]]


# ---- Reading the source files ----


def _read(path: str) -> bytes:
    if get_settings().bucket:
        return bytes(files.bucket().blob(path).download_as_bytes())
    data = Path(get_settings().data_dir)
    return (data / path if path.startswith("rules/") else data / "rag" / path).read_bytes()


def _pdf_sections(path: str, headings: tuple[str, ...]) -> list[tuple[str, str]]:
    """(heading, text) for each wanted heading of a PDF, in order."""
    pages = PdfReader(io.BytesIO(_read(path))).pages
    text = unicodedata.normalize("NFKC", "\n".join(page.extract_text() for page in pages))
    found: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.strip() in headings + OTHER_HEADINGS:
            found.append((line.strip(), []))
        elif found:  # lines above the first heading are the document header
            found[-1][1].append(line.strip())
    return [(heading, " ".join(lines)) for heading, lines in found if heading in headings]


def _passages(
    kind: str, doc_id: str, title: str, version: str, effective: str, path: str, types: list[str]
) -> list[Passage]:
    """One passage for each section. Each dispute type becomes a field to filter on."""
    headings = SOP_HEADINGS if kind == "sops" else POLICY_HEADINGS
    passages = []
    for number, (section, body) in enumerate(_pdf_sections(path, headings), start=1):
        metadata: dict[str, Any] = {
            "collection": kind,
            "doc_id": doc_id,
            "version": version,
            "effective_from": effective,  # search skips it before this date
            "section": section,
        }
        metadata.update(dict.fromkeys(types, "yes"))
        text = f"{title}: {section}\n{body}"  # the title names the document in every passage
        passages.append((f"{kind}:{doc_id}:{number}", text, metadata))
    return passages


# ---- One function for each collection ----


def _sops() -> list[Passage]:
    rules = json.loads(_read("rules/sop_rules.json"))["rules"]
    types = {rule["sop_id"]: rule["dispute_types"] or [GENERAL] for rule in rules}
    passages = []
    for row in json.loads(_read("sops/sop_index.json"))["policies"]:
        about = row["metadata"]
        if about["document_status"] != "retired":
            passages += _passages(
                "sops",
                row["sop_id"],
                row["title"],
                about["document_version"],
                about["effective_date"],
                "sops/" + row["file"],
                types[row["sop_id"]],
            )
    return passages


def _policies() -> list[Passage]:
    passages = []
    for row in json.loads(_read("policies/policy_index.json"))["policies"]:
        passages += _passages(
            "policies",
            row["policy_id"],
            row["title"],
            row["version"],
            row["effective_date"],
            "policies/" + row["file"],
            [row["dispute_type"]],
        )
    return passages


def _history() -> list[Passage]:
    """One passage for each past case."""
    passages = []
    for line in _read("history/history.jsonl").decode().splitlines():
        row = json.loads(line)
        text = f"{row['complaint']}\n{row['finding']}\n{row['decision']}"
        metadata = {
            "collection": "history",
            "doc_id": row["history_id"],
            row["dispute_type"]: "yes",
        }
        passages.append((f"history:{row['history_id']}", text, metadata))
    return passages


def all_passages() -> list[Passage]:
    return _sops() + _policies() + _history()
