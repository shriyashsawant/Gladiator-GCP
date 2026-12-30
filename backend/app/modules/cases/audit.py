"""Administrator timeline across case history and separate index operations."""

import base64
import binascii
import json
import re
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Any

from app.core.masking import mask_for_model
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import HistoryEvent
from app.modules.cases.store import FirestoreDocuments, MemoryDocuments, get_store
from app.modules.retrieval.audit import get_audit


def safe_event(event: dict[str, Any]) -> dict[str, Any]:
    """One redaction boundary for both administrator audit endpoints."""
    parsed = HistoryEvent.model_validate(event)
    data = parsed.model_dump(mode="json", exclude={"recommended_text", "final_text"})
    data["case_id"] = event.get("case_id")
    for name, value in data.items():
        if isinstance(value, str) and name != "at":
            data[name] = mask_for_model(value)
    data["event_type"] = parsed.event_type or "human"
    decided = {
        "approve": "APPROVED", "edit": "APPROVED", "reject": "REJECTED",
        "escalate": "ESCALATE", "send_back": "READY_FOR_REVIEW", "restore": "RECEIVED",
    }
    status = (event.get("status") or parsed.retrieval_status
              or (parsed.new_status.value if parsed.new_status else None)
              or decided.get(parsed.action))
    data["status"] = mask_for_model(status) if isinstance(status, str) else None
    return data


def _matches(
    event: dict[str, Any], event_type: str | None, status: str | None,
    date_from: date | None, date_to: date | None,
) -> bool:
    day = date.fromisoformat(event["at"][:10])
    return (
        (event_type is None or event["event_type"] == event_type)
        and (status is None or event["status"] == status)
        and (date_from is None or day >= date_from)
        and (date_to is None or day <= date_to)
    )


def _signature(filters: dict[str, str | None]) -> str:
    return sha256(json.dumps(filters, sort_keys=True).encode()).hexdigest()[:16]


def _decode(cursor: str | None, signature: str) -> dict[str, Any]:
    if cursor is None:
        return {}
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(values, dict) or values.get("filter") != signature:
            raise ValueError
        return values
    except (ValueError, UnicodeDecodeError, TypeError, binascii.Error):
        raise AppError(ErrorCode.INVALID_INPUT, "Invalid audit cursor.", 400) from None


def _encode(signature: str, **positions: Any) -> str:
    data = json.dumps({"filter": signature, **positions}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _memory_page(
    documents: MemoryDocuments, case_id: str | None, event_type: str | None, status: str | None,
    date_from: date | None, date_to: date | None, limit: int,
    position: dict[str, Any], signature: str,
) -> dict[str, Any]:
    events = [
        {**event, "case_id": key}
        for key, entries in documents.events.items() if case_id is None or key == case_id
        for event in entries
    ]
    if case_id is None:
        events.extend(get_audit().events())
    safe = sorted((safe_event(event) for event in events),
                  key=lambda event: event["at"], reverse=True)
    found = [event for event in safe if _matches(event, event_type, status, date_from, date_to)]
    offset = position.get("offset", 0)
    if not isinstance(offset, int) or offset < 0:
        raise AppError(ErrorCode.INVALID_INPUT, "Invalid audit cursor.", 400)
    items = found[offset:offset + limit]
    after = offset + len(items)
    return {"items": items, "next_cursor": _encode(signature, offset=after)
            if after < len(found) else None}


class _Stream:
    """A bounded Firestore query, resumed by its last consumed document."""

    def __init__(
        self, query: Any, client: Any, after: str | None, size: int, prefix: str,
    ) -> None:
        self.query = query
        self.client = client
        self.after = after
        self.size = size
        self.prefix = prefix
        self.buffer: list[Any] = []
        self.exhausted = False

    def peek(self) -> Any | None:
        if not self.buffer and not self.exhausted:
            query = self.query
            if self.after:
                if not isinstance(self.after, str) or not _valid_path(self.after, self.prefix):
                    raise AppError(ErrorCode.INVALID_INPUT, "Invalid audit cursor.", 400)
                snapshot = self.client.document(self.after).get()
                if not snapshot.exists:
                    raise AppError(ErrorCode.INVALID_INPUT, "Audit cursor expired.", 400)
                query = query.start_after(snapshot)
            self.buffer = list(query.limit(self.size).stream())
            self.exhausted = not self.buffer
        return self.buffer[0] if self.buffer else None

    def pop(self) -> Any:
        snapshot = self.buffer.pop(0)
        self.after = snapshot.reference.path
        return snapshot


def _valid_path(path: str, prefix: str) -> bool:
    parts = path.split("/")
    if prefix == "admin_audit/":
        return len(parts) == 2 and parts[0] == "admin_audit"
    return (len(parts) == 4 and parts[0] == "cases" and parts[2] == "history"
            and path.startswith(prefix))


def _firestore_streams(
    documents: FirestoreDocuments, case_id: str | None,
    date_from: date | None, date_to: date | None, limit: int,
    position: dict[str, Any],
) -> list[_Stream]:
    from google.cloud import firestore

    client = documents.client
    case_query = (documents.collection.document(case_id).collection("history")
                  if case_id else client.collection_group("history"))
    index_query = client.collection("admin_audit")
    streams = []
    for query, after, prefix in (
        (case_query, position.get("case"), f"cases/{case_id}/history/" if case_id else "cases/"),
        (index_query, position.get("index"), "admin_audit/"),
    ):
        if case_id and prefix == "admin_audit/":
            continue
        if date_from:
            query = query.where(filter=firestore.FieldFilter(
                "at", ">=", datetime.combine(date_from, datetime.min.time(), UTC),
            ))
        if date_to and date_to != date.max:
            query = query.where(filter=firestore.FieldFilter(
                "at", "<", datetime.combine(date_to + timedelta(days=1), datetime.min.time(), UTC),
            ))
        query = query.order_by("at", direction=firestore.Query.DESCENDING)
        streams.append(_Stream(query, client, after, limit + 1, prefix))

    return streams


def _snapshot_event(snapshot: Any) -> dict[str, Any] | None:
    path = snapshot.reference.path
    if not (_valid_path(path, "cases/") or _valid_path(path, "admin_audit/")):
        return None
    return safe_event({**(snapshot.to_dict() or {}),
                       "case_id": path.split("/")[1] if path.startswith("cases/") else None})


def _firestore_page(
    documents: FirestoreDocuments, case_id: str | None,
    event_type: str | None, status: str | None,
    date_from: date | None, date_to: date | None, limit: int,
    position: dict[str, Any], signature: str,
) -> dict[str, Any]:
    streams = _firestore_streams(documents, case_id, date_from, date_to, limit, position)
    items: list[dict[str, Any]] = []
    saved: dict[str, str | None] = {}
    while True:
        available = [(stream.peek(), stream) for stream in streams]
        active = [(snapshot, stream) for snapshot, stream in available if snapshot is not None]
        if not active:
            return {"items": items, "next_cursor": None}
        snapshot, stream = max(
            active, key=lambda pair: (pair[0].get("at"), pair[0].reference.path),
        )
        stream.pop()
        event = _snapshot_event(snapshot)
        if event is None or not _matches(event, event_type, status, date_from, date_to):
            continue
        if len(items) == limit:
            return {"items": items, "next_cursor": _encode(signature, **saved)}
        items.append(event)
        saved = {"case": streams[0].after, "index": streams[1].after if len(streams) > 1 else None}


def timeline(
    *, case_id: str | None = None, event_type: str | None = None,
    status: str | None = None, date_from: date | None = None, date_to: date | None = None,
    limit: int = 20, cursor: str | None = None,
) -> dict[str, Any]:
    """A page of redacted events; legacy records remain visible under every filter."""
    if date_from and date_to and date_from > date_to:
        raise AppError(ErrorCode.INVALID_INPUT, "Invalid audit date range.", 400)
    if case_id and not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", case_id):
        raise AppError(ErrorCode.INVALID_INPUT, "Invalid case ID.", 400)
    filters = {"case_id": case_id, "event_type": event_type, "status": status,
               "date_from": str(date_from), "date_to": str(date_to)}
    signature = _signature(filters)
    position = _decode(cursor, signature)
    documents = get_store()
    if isinstance(documents, FirestoreDocuments):
        return _firestore_page(documents, case_id, event_type, status, date_from, date_to,
                               limit, position, signature)
    return _memory_page(documents, case_id, event_type, status, date_from, date_to,
                        limit, position, signature)
