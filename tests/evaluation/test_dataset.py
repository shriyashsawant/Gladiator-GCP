import json
from pathlib import Path
from typing import Any

from app.modules.triage.schemas import Category, DisputeType

DATA = Path(__file__).parents[2] / "dataset"


def rows(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (DATA / name).read_text().splitlines()]


def catalog(name: str, key: str) -> dict[str, Any]:
    return {row["sop_id"]: row for row in json.loads((DATA / "sops" / name).read_text())[key]}


def test_labels_match_the_contracts() -> None:
    for row in rows("expected_outcomes.jsonl"):
        outcome = row["expected_outcome"]
        category = Category(outcome["category"])
        if category is Category.DISPUTE:
            DisputeType(outcome["subtype"])
        else:
            assert outcome["subtype"] is None


def test_expected_sops_exist_and_were_in_force() -> None:
    received = {
        r["fixture_id"]: r["app_request"]["received_at"] for r in rows("pipeline_inputs.jsonl")
    }
    rules = catalog("sop_rules.json", "rules")
    for row in rows("expected_outcomes.jsonl"):
        policy = row["expected_outcome"]["policy_retrieval"]
        for sop_id in policy["sop_ids"]:
            assert sop_id in rules
            assert policy["effective_date"] <= received[row["sample_id"]][:10]


def test_template_replies_have_a_template() -> None:
    templates = catalog("reply_templates.json", "templates")
    for row in rows("expected_outcomes.jsonl"):
        outcome = row["expected_outcome"]
        if outcome["reply_decision"]["decision"] == "approved_template":
            assert outcome["policy_retrieval"]["sop_ids"][0] in templates
