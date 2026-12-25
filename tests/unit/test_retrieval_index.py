import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core import models
from app.core.settings import get_settings
from app.modules.retrieval import index_file, service

DATA = Path(__file__).resolve().parents[2] / "dataset"


class FakeEmbeddings:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, float(len(text)), 0.5] for text in texts]


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the dataset that a test may change, with no bucket and no model."""
    folder = tmp_path / "dataset"
    for name in ("sops", "policies"):
        shutil.copytree(DATA / name, folder / name)
    shutil.copy(DATA / "history.jsonl", folder)
    monkeypatch.setenv("RECORDS_PATH", str(folder / "records.jsonl"))
    monkeypatch.setenv("FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("BUCKET", "")
    monkeypatch.setattr(models, "embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(index_file, "_cached", None)
    get_settings.cache_clear()
    yield folder
    get_settings.cache_clear()


def counts() -> dict[str, int]:
    return {name: c.count() for name, c in service.load_collections().items()}


def test_all_three_collections_load_and_running_twice_adds_nothing(data: Path) -> None:
    service.reindex()
    first = counts()
    service.reindex()
    assert counts() == first
    assert first["sops"] > 39 and first["policies"] >= 8 and first["history"] == 40
    found = index_file.latest()
    assert found is not None
    sops = {m["doc_id"] for m in found[1]["metadatas"] if m["collection"] == "sops"}
    assert len(sops) == 39 and "SOP-PAY-04" in sops


def test_a_retired_sop_is_left_out(data: Path) -> None:
    index = data / "sops/sop_index.json"
    text = index.read_text().replace("synthetic_demo_not_approved", "retired", 1)  # the first one
    index.write_text(text)
    service.reindex()
    found = index_file.latest()
    assert found is not None
    assert "SOP-PAY-04" not in {m["doc_id"] for m in found[1]["metadatas"]}


def test_a_missing_file_publishes_nothing(data: Path) -> None:
    (data / "policies/POL-01.md").unlink()
    with pytest.raises(FileNotFoundError):
        service.reindex()
    assert index_file.latest() is None
