import shutil
from collections.abc import Iterator
from pathlib import Path

import chromadb
import pytest
from chromadb.api.shared_system_client import SharedSystemClient

from app.core import models
from app.core.settings import get_settings
from app.modules.records import repository as records
from app.modules.retrieval import dense, index_file, service, sources, store
from app.modules.triage.schemas import Analysis

DATA = Path(__file__).resolve().parents[2] / "dataset"


class FakeEmbeddings:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, float(len(text)), 0.5] for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the dataset that a test may change, with no bucket and no model."""
    folder = tmp_path / "dataset"
    for name in ("rag", "rules"):
        shutil.copytree(DATA / name, folder / name)
    monkeypatch.setenv("DATA_DIR", str(folder))
    monkeypatch.setenv("FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setattr(models, "embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(index_file, "_cached", None)
    get_settings.cache_clear()
    yield folder
    get_settings.cache_clear()


def counts() -> dict[str, int]:
    stores = store.load_collections()
    return {name: len(chroma.get()["ids"]) for name, chroma in stores.items()}


def test_all_three_collections_load_and_running_twice_adds_nothing(data: Path) -> None:
    store.reindex()
    first = counts()
    store.reindex()
    assert counts() == first
    assert first["sops"] > 39 and first["policies"] >= 8 and first["history"] == 40
    found = index_file.latest()
    assert found is not None
    sops = {m["doc_id"] for m in found[1]["metadatas"] if m["collection"] == "sops"}
    assert len(sops) == 39 and "SOP-PAY-04" in sops


def test_a_retired_sop_is_left_out(data: Path) -> None:
    index = data / "rag/sops/sop_index.json"
    text = index.read_text().replace("synthetic_demo_not_approved", "retired", 1)  # the first one
    index.write_text(text)
    store.reindex()
    found = index_file.latest()
    assert found is not None
    assert "SOP-PAY-04" not in {m["doc_id"] for m in found[1]["metadatas"]}


def test_a_missing_file_publishes_nothing(data: Path) -> None:
    (data / "rag/policies/POL-01.pdf").unlink()
    with pytest.raises(FileNotFoundError):
        store.reindex()
    assert index_file.latest() is None


def analysis(category: str, dispute_type: str | None) -> Analysis:
    return Analysis(
        category=category,
        dispute_type=dispute_type,
        priority="MEDIUM",
        entities=[],
        missing_facts=[],
        summary="charged twice",
        confidence=1,
        uncertain=False,
    )


def test_search_only_returns_documents_for_that_kind_of_dispute(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "NO_MATCH_BELOW", -1.0)  # the fake scores mean nothing
    store.reindex()
    found = service.search(analysis("DISPUTE", "DUPLICATE_CHARGE"))
    assert [hit.sop_id for hit in found.hits] == ["SOP-PAY-04"]
    assert [policy.doc_id for policy in found.policies] == ["POL-01"]
    assert len(found.history) == 2

    general = service.search(analysis("GENERAL_QUERY", None))
    assert len(general.hits) == 3 and general.policies == []


def test_search_says_no_match_when_nothing_is_close(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert service.search(analysis("DISPUTE", "OTHER")).status == "no_match"  # no index yet
    store.reindex()
    monkeypatch.setattr(service, "NO_MATCH_BELOW", 2.0)
    assert service.search(analysis("DISPUTE", "OTHER")).status == "no_match"
    assert service.search(analysis("NON_ACTIONABLE", None)).hits == []


def test_a_delivery_sop_needs_an_order_marked_delivered(
    data: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "NO_MATCH_BELOW", -1.0)
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "orders.db"))
    get_settings.cache_clear()
    records.build(str(tmp_path / "orders.db"), str(DATA / "records/orders.jsonl"))
    store.reindex()
    late = analysis("DISPUTE", "DELIVERY_ISSUE")
    assert service.search(late).status == "no_match"

    missing = late.model_copy(update={"summary": "ORD-900061 says delivered, nothing came"})
    assert [hit.sop_id for hit in service.search(missing).hits] == ["SOP-DEL-05"]


def test_a_matched_sop_is_shown_whole_and_in_order(data: Path) -> None:
    store.reindex()
    text = dense.whole(store.load_collections()["sops"], "SOP-SUB-03")
    headings = [block.split("\n")[0] for block in text.split("\n\n")]
    assert headings == list(sources.SOP_HEADINGS)


def test_a_rebuild_keeps_the_index_still_in_use_and_drops_older_ones(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(index_file, "CHECK_EVERY", 0)  # see each rebuild at once
    store.reindex()
    first = store.load_collections()["sops"]
    store.reindex()
    store.load_collections()
    assert first.get()["ids"]  # a search that started before the rebuild still works
    store.reindex()
    store.load_collections()
    client = chromadb.PersistentClient(path=get_settings().chroma_path)
    assert len(client.list_collections()) == 2 * len(store.COLLECTIONS)


def test_a_half_written_or_damaged_copy_is_rebuilt_from_the_published_index(data: Path) -> None:
    store.reindex()
    whole = counts()
    sops = store.load_collections()["sops"]
    sops.delete(ids=sops.get()["ids"][5:])
    assert counts() == whole

    SharedSystemClient.clear_system_cache()  # as after a restart
    (Path(get_settings().chroma_path) / "chroma.sqlite3").write_bytes(b"broken" * 500)
    assert counts() == whole
