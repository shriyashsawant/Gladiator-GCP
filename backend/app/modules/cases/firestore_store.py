"""Cases kept in Firestore. The same methods as memory_store.py."""

from typing import Any

from app.modules.cases.store_rules import ANY, can_decide, claimed_fields


class FirestoreDocuments:
    def __init__(self) -> None:
        from google.cloud import firestore

        self.client = firestore.Client()
        self.collection = self.client.collection("cases")

    def get(self, key: str) -> dict[str, Any] | None:
        return self.collection.document(key).get().to_dict()

    def write(self, key: str, fields: dict[str, Any]) -> None:
        self.collection.document(key).set(fields, merge=list(fields))  # type: ignore[arg-type]

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        from google.api_core.exceptions import AlreadyExists

        try:
            self.collection.document(key).create(fields)
        except AlreadyExists:
            return False
        return True

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        from google.cloud import firestore

        ref = self.collection.document(key)

        # A transaction: two requests cannot both take the lock.
        @firestore.transactional
        def lock(transaction: Any) -> dict[str, Any] | None:
            document: dict[str, Any] | None = ref.get(transaction=transaction).to_dict()
            if document is None:
                return None
            claimed = claimed_fields(document, seconds)
            transaction.update(ref, claimed)
            return {**document, **claimed}

        result: dict[str, Any] | None = lock(self.client.transaction())
        return result

    def cases(
        self, fields: list[str], holder: str | None, statuses: list[str], skip: int, limit: int
    ) -> list[dict[str, Any]]:
        # Reads only this page (and, for later pages, the cases skipped over).
        query = self._matching(holder, statuses).order_by("act_by")
        page = query.select(fields).offset(skip).limit(limit)  # leaves out the large checkpoint
        return [document.to_dict() or {} for document in page.stream()]

    def count(self, holder: str | None, statuses: list[str]) -> int:
        # Firestore counts from its index: one read for up to 1,000 cases.
        return int(self._matching(holder, statuses).count().get()[0][0].value)

    def _matching(self, holder: str | None, statuses: list[str]) -> Any:
        from google.cloud import firestore

        query = self.collection.where(filter=firestore.FieldFilter("status", "in", statuses))
        if holder != ANY:  # == None matches a case assigned to nobody
            query = query.where(filter=firestore.FieldFilter("assigned_to", "==", holder))
        return query

    def history(self, key: str) -> list[dict[str, Any]]:
        events = self.collection.document(key).collection("history").order_by("at")
        return [event.to_dict() for event in events.stream()]

    def record(
        self, key: str, fields: dict[str, Any], event_id: str, event: dict[str, Any]
    ) -> None:
        ref = self.collection.document(key)
        batch = self.client.batch()
        batch.set(ref, fields, merge=list(fields))
        batch.set(ref.collection("history").document(event_id), event)
        batch.commit()

    def every(self, fields: list[str]) -> list[dict[str, Any]]:
        return [document.to_dict() or {} for document in self.collection.select(fields).stream()]

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        from google.cloud import firestore

        ref = self.collection.document(key)

        # A transaction: of two decisions on one version, only one succeeds.
        @firestore.transactional
        def save(transaction: Any) -> bool:
            if not can_decide(ref.get(transaction=transaction).to_dict(), version):
                return False
            transaction.update(ref, {**fields, "version": version + 1})
            transaction.set(ref.collection("history").document(), event)
            return True

        result: bool = save(self.client.transaction())
        return result
