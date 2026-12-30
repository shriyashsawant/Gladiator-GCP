"""The case documents, one per case in `cases/{id}`: which store is in use."""

from functools import lru_cache

from app.core.settings import get_settings
from app.modules.cases.firestore_store import FirestoreDocuments as FirestoreDocuments
from app.modules.cases.memory_store import MemoryDocuments as MemoryDocuments
from app.modules.cases.store_rules import ANY as ANY
from app.modules.cases.store_rules import Busy as Busy

Documents = MemoryDocuments | FirestoreDocuments


@lru_cache
def get_store() -> Documents:
    local = get_settings().app_env == "local"
    return MemoryDocuments() if local else FirestoreDocuments()
