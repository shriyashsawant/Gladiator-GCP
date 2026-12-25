import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from unstructured.partition.text import partition_text

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.retrieval import index_file
from app.modules.retrieval.schemas import SopSearchResult
from app.modules.triage.schemas import Analysis

log = logging.getLogger(__name__)


def _optional_fields(row: dict[str, Any], sop: bool) -> dict[str, str]:
    source = row.get("metadata", {}) if sop else row
    optional = {}
    for field in ("effective_date", "market"):
        value = source.get(field)
        if isinstance(value, str) and value:
            optional[field] = value
    return optional


def _sections(path: Path) -> Iterator[tuple[int, str, str]]:
    parts = re.split(r"(?m)^## (.+)\r?$", path.read_text(encoding="utf-8"))
    for number in range(1, len(parts), 2):
        text = "\n".join(str(element) for element in partition_text(text=parts[number + 1]))
        if text.strip():
            yield (number + 1) // 2, parts[number], text


def _markdown_chunks(
    root: Path, row: dict[str, Any], kind: str
) -> dict[str, tuple[str, dict[str, str]]]:
    sop = kind == "sops"
    doc_id = row.get("sop_id" if sop else "policy_id")
    version = row.get("metadata", {}).get("document_version") if sop else row.get("version")
    source = row.get("source_markdown" if sop else "file")
    if not (isinstance(doc_id, str) and doc_id and isinstance(version, str)
            and version and isinstance(source, str) and source):
        log.warning("Skipped %s document with missing required metadata", kind)
        return {}
    path = (root / source).resolve()
    if path.suffix != ".md" or not path.is_relative_to(root.resolve()):
        log.warning("Skipped %s document with invalid source", kind)
        return {}
    try:
        chunks: dict[str, tuple[str, dict[str, str]]] = {}
        for number, section, text in _sections(path):
            metadata: dict[str, str] = {"collection": kind, "doc_id": doc_id, "version": version,
                        "source": f"{kind}/{source}", "section": section,
                        "section_id": str(number)}
            metadata.update(_optional_fields(row, sop))
            chunks[f"{kind}:{doc_id}:{version}:{metadata['section_id']}"] = (text, metadata)
        if not chunks:
            log.warning("Skipped empty %s document", kind)
        return chunks
    except Exception:
        log.warning("Skipped unreadable %s document", kind)
        return {}


def _history_chunks(path: Path) -> dict[str, tuple[str, dict[str, str]]]:
    chunks = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            row = json.loads(line)
            doc_id = row["history_id"]
            text = "\n".join(str(element) for element in partition_text(
                text="\n".join(str(row[field]) for field in ("complaint", "finding", "decision"))
            ))
            if not isinstance(doc_id, str) or not doc_id or not text.strip():
                raise ValueError
            metadata = {"collection": "history", "doc_id": doc_id,
                        "source": f"history.jsonl:{line_number}", "section_id": doc_id}
            if isinstance(row.get("market"), str) and row["market"]:
                metadata["market"] = row["market"]
            chunks[f"history:{doc_id}"] = (text, metadata)
        except Exception:
            log.warning("Skipped malformed history record")
    return chunks


def reindex() -> None:
    data = Path(get_settings().records_path).resolve().parent
    chunks: dict[str, tuple[str, dict[str, str]]] = {}
    try:
        sops = json.loads((data / "sops/sop_index.json").read_text(encoding="utf-8"))
        policies = json.loads((data / "policies/policy_index.json").read_text(encoding="utf-8"))
        for row in sops["policies"]:
            if not isinstance(row, dict) or not isinstance(row.get("metadata"), dict):
                log.warning("Skipped SOP with invalid metadata")
                continue
            if row["metadata"].get("document_status") != "approved":
                log.warning("Skipped SOP without verified approval")
                continue
            chunks.update(_markdown_chunks(data / "sops", row, "sops"))
        for row in policies["policies"]:
            if not isinstance(row, dict):
                log.warning("Skipped policy with invalid metadata")
                continue
            chunks.update(_markdown_chunks(data / "policies", row, "policies"))
        chunks.update(_history_chunks(data / "history.jsonl"))
        index_file.publish(list(chunks), [item[0] for item in chunks.values()],
                           [item[1] for item in chunks.values()])
    except Exception:
        raise AppError(ErrorCode.BUSY, "SOP indexing unavailable.", 503, True) from None


def search(analysis: Analysis) -> SopSearchResult:
    raise not_built("EDM-08")
