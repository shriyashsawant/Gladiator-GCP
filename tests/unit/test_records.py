import json
from pathlib import Path

from app.modules.records import repository

FIXTURES = Path(__file__).parents[2] / "dataset/synthetic_world_fixtures.jsonl"


def test_every_order_is_loaded_and_can_be_looked_up(tmp_path: Path) -> None:
    db = str(tmp_path / "edm.db")
    counts = repository.build(db, str(FIXTURES))
    assert counts == repository.build(db, str(FIXTURES))  # safe to rebuild
    with FIXTURES.open() as lines:
        worlds = [json.loads(line) for line in lines]
    assert counts["orders"] == sum(bool(w["order"]) for w in worlds)
    assert counts["payments"] == sum(len(w["payment_events"]) for w in worlds)
    order = repository.find_order(db, "ORD-900001")
    assert order and order["payments"][0]["amount_minor_units"] == 489900
    assert repository.find_order(db, "ORD-000000") is None
