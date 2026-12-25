import json
from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.core import models
from app.core.identity import Role, User, issue_token
from app.core.settings import Settings, get_settings
from app.main import app
from app.modules.retrieval import index_file, service

DATA = Path(__file__).resolve().parents[2] / "dataset"


class FakeEmbeddings:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, float(len(text)), 0.5] for text in texts]


def test_supplied_data_reindexes_without_duplicates(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    settings = Settings(records_path=str(DATA / "synthetic_world_fixtures.jsonl"),
                        files_dir=str(tmp_path))
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    monkeypatch.setattr(index_file, "get_settings", lambda: settings)
    monkeypatch.setattr(models, "embeddings", lambda: FakeEmbeddings())
    service.reindex()
    assert (tmp_path / index_file.NAME).is_file()
    first = index_file.latest()
    assert first is not None
    collections = index_file.load_collections()
    assert {name: collection.count() for name, collection in collections.items()} == {
        "sops": 0, "policies": 24, "history": 40,
    }
    assert len(first[1]["ids"]) == len(set(first[1]["ids"]))
    assert all(len(vector) == 3 for vector in first[1]["vectors"])
    assert all(meta["source"] and meta["section_id"] for meta in first[1]["metadatas"])
    service.reindex()
    second = index_file.latest()
    assert second is not None
    assert second[1]["ids"] == first[1]["ids"]
    counts = {name: collection.count()
              for name, collection in index_file.load_collections().items()}
    assert counts == {
        "sops": 0, "policies": 24, "history": 40,
    }


def test_only_approved_sop_is_indexed(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    root = tmp_path / "dataset"
    (root / "sops/source").mkdir(parents=True)
    (root / "policies").mkdir()
    source = DATA / "sops/source/SOP-PAY-02.md"
    (root / "sops/source/SOP-PAY-02.md").write_bytes(source.read_bytes())
    approved = {"sop_id": "SOP-PAY-02", "source_markdown": "source/SOP-PAY-02.md",
                "metadata": {"document_version": "1.0", "document_status": "approved",
                             "effective_date": "2026-01-01"}}
    retired = {**approved, "metadata": {**approved["metadata"], "document_status": "retired"}}
    (root / "sops/sop_index.json").write_text(json.dumps({"policies": [retired, approved]}))
    missing = {"policy_id": "POL-X", "version": "1.0", "file": "missing.md"}
    (root / "policies/policy_index.json").write_text(json.dumps({"policies": [missing]}))
    (root / "history.jsonl").write_text("invalid JSON\n")
    settings = Settings(records_path=str(root / "synthetic_world_fixtures.jsonl"),
                        files_dir=str(tmp_path / "storage"))
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    monkeypatch.setattr(index_file, "get_settings", lambda: settings)
    monkeypatch.setattr(models, "embeddings", lambda: FakeEmbeddings())
    service.reindex()
    found = index_file.latest()
    assert found is not None
    assert len(found[1]["ids"]) == 7
    assert all(meta["version"] == "1.0" for meta in found[1]["metadatas"])
    assert all("market" not in meta for meta in found[1]["metadatas"])
    assert index_file.load_collections()["sops"].count() == 7


def test_reindex_route_requires_admin_and_reports_failures(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    settings = Settings(jwt_secret="t" * 32, records_path=str(tmp_path / "missing.jsonl"))
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    client = TestClient(app)
    admin = issue_token(User(user_id="admin", role=Role.ADMIN), settings)
    officer = issue_token(User(user_id="officer", role=Role.OFFICER), settings)
    try:
        assert client.post("/api/admin/sops/reindex").status_code == 401
        assert client.post("/api/admin/sops/reindex", headers={
            "Authorization": f"Bearer {officer}"}).status_code == 403
        response = client.post("/api/admin/sops/reindex", headers={
            "Authorization": f"Bearer {admin}"})
        assert response.status_code == 503
        assert response.json()["message"] == "SOP indexing unavailable."
        settings.records_path = str(DATA / "synthetic_world_fixtures.jsonl")
        settings.files_dir = str(tmp_path / "storage")
        monkeypatch.setattr(index_file, "get_settings", lambda: settings)
        monkeypatch.setattr(models, "embeddings", lambda: FakeEmbeddings())
        assert client.post("/api/admin/sops/reindex", headers={
            "Authorization": f"Bearer {admin}"}).status_code == 202
    finally:
        app.dependency_overrides.clear()
