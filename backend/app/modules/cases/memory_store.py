"""Cases kept in memory, for local runs and tests. Lost on restart."""

from threading import Lock
from typing import Any

from app.modules.cases.store_rules import ANY, can_decide, claimed_fields


class MemoryDocuments:
    """Lost on restart."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self._guard = Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        document = self.data.get(key)
        return None if document is None else dict(document)

    def write(self, key: str, fields: dict[str, Any]) -> None:
        """Replace these fields and keep the others. Creates the document if missing."""
        self.data[key] = {**self.data.get(key, {}), **fields}

    def create(self, key: str, fields: dict[str, Any]) -> bool:
        """Write a new document. False, and nothing changes, if it already exists."""
        with self._guard:
            if key in self.data:
                return False
            self.data[key] = dict(fields)
            return True

    def claim(self, key: str, seconds: int) -> dict[str, Any] | None:
        """Read and lock in one step. None if missing, Busy if already locked."""
        with self._guard:
            if key not in self.data:
                return None
            self.data[key].update(claimed_fields(self.data[key], seconds))
            return dict(self.data[key])

    def cases(
        self, fields: list[str], holder: str | None, statuses: list[str], skip: int, limit: int
    ) -> list[dict[str, Any]]:
        """One page of the holder's cases (None: the agent's), nearest deadline first."""
        found = sorted(
            self._matching(holder, statuses),
            key=lambda d: (d.get("act_by") is not None, d.get("act_by") or 0, d.get("case_id", "")),
        )
        return [{k: v for k, v in d.items() if k in fields} for d in found[skip : skip + limit]]

    def count(self, holder: str | None, statuses: list[str]) -> int:
        return len(self._matching(holder, statuses))

    def _matching(self, holder: str | None, statuses: list[str]) -> list[dict[str, Any]]:
        return [
            document
            for document in self.data.values()
            if document.get("status") in statuses
            and (holder == ANY or document.get("assigned_to") == holder)
        ]

    def history(self, key: str) -> list[dict[str, Any]]:
        return list(self.events.get(key, []))

    def record(
        self, key: str, fields: dict[str, Any], event_id: str, event: dict[str, Any]
    ) -> None:
        """Save the case and one history entry together. The same ID is never added twice."""
        with self._guard:
            self.data.setdefault(key, {}).update(fields)
            events = self.events.setdefault(key, [])
            if all(saved.get("id") != event_id for saved in events):
                events.append({**event, "id": event_id})

    def every(self, fields: list[str]) -> list[dict[str, Any]]:
        return [{k: v for k, v in d.items() if k in fields} for d in self.data.values()]

    def decide(self, key: str, version: int, fields: dict[str, Any], event: dict[str, Any]) -> bool:
        """Change the case and add to its history together, or do neither."""
        with self._guard:
            if not can_decide(self.data.get(key), version):
                return False
            self.data[key].update(fields, version=version + 1)
            self.events.setdefault(key, []).append(event)
            return True
