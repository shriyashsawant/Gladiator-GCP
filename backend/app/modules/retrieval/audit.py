"""Reindex attempts live outside case history, including failed attempts."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from threading import Lock
from time import perf_counter
from typing import Any
from uuid import uuid4

from app.core.masking import mask_for_model
from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.retrieval import store

LEASE = timedelta(minutes=5)  # longer than the indexing service request timeout


def _claim_fields(current: dict[str, Any]) -> dict[str, Any] | None:
    if current["status"] == "completed":
        return None
    now = datetime.now(UTC)
    started = current.get("started_at", current["at"])
    if current["status"] == "started" and now - started < LEASE:
        raise AppError(ErrorCode.BUSY, "Reindex is still running.", 503, True)
    return {"status": "started", "started_at": now}


class ReindexAudit:
    def __init__(self) -> None:
        self.local: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def _collection(self) -> Any:
        from google.cloud import firestore

        return firestore.Client().collection("admin_audit")

    def begin(self, key: str, event: dict[str, Any]) -> bool:
        if get_settings().app_env == "local":
            with self._lock:
                if key in self.local:
                    fields = _claim_fields(self.local[key])
                    if fields is None:
                        return False
                    self.local[key].update(fields)
                    return True
                self.local[key] = event
                return True
        from google.cloud import firestore

        client = firestore.Client()
        ref = client.collection("admin_audit").document(key)

        @firestore.transactional
        def claim(transaction: Any) -> bool:
            current = ref.get(transaction=transaction)
            if current.exists:
                fields = _claim_fields(current.to_dict() or {})
                if fields is None:
                    return False
                transaction.update(ref, fields)
            else:
                transaction.create(ref, event)
            return True

        return bool(claim(client.transaction()))

    def finish(self, key: str, fields: dict[str, Any]) -> None:
        if get_settings().app_env == "local":
            with self._lock:
                self.local[key].update(fields)
        else:
            self._collection().document(key).update(fields)

    def events(self) -> list[dict[str, Any]]:
        if get_settings().app_env == "local":
            with self._lock:
                return [dict(event) for event in self.local.values()]
        return [snapshot.to_dict() or {} for snapshot in self._collection().stream()]


@lru_cache
def get_audit() -> ReindexAudit:
    return ReindexAudit()


def reindex(*, actor_id: str, automatic: bool, event_id: str | None = None) -> None:
    """One Eventarc delivery ID yields one audit record; manual requests are independent."""
    key = (
        f"event-{sha256(event_id.encode()).hexdigest()}"
        if automatic and event_id else uuid4().hex
    )
    event = {
        "case_id": None, "actor_id": "system" if automatic else mask_for_model(actor_id),
        "actor_role": "system" if automatic else "administrator",
        "event_type": "automated" if automatic else "human",
        "action": "reindex_automatic" if automatic else "reindex_manual",
        "reason": "Search index rebuild requested.", "at": datetime.now(UTC),
        "status": "started", "started_at": datetime.now(UTC),
        "duration_ms": None, "failure": None,
    }
    audit = get_audit()
    if not audit.begin(key, event):
        return
    started = perf_counter()
    try:
        store.reindex()
    except Exception:
        audit.finish(key, {
            "status": "failed", "duration_ms": round((perf_counter() - started) * 1000),
            "failure": "reindex_failed", "reason": "Search index rebuild failed.",
        })
        raise
    audit.finish(key, {
        "status": "completed", "duration_ms": round((perf_counter() - started) * 1000),
        "reason": "Search index rebuilt.",
    })
