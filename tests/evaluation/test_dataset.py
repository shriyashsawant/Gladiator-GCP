import json
import re
from pathlib import Path
from typing import Any

from app.modules.triage.schemas import Category, DisputeType

DATA = Path(__file__).parents[2] / "dataset"


def rows(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (DATA / name).read_text().splitlines()]


def catalog(name: str, key: str) -> dict[str, Any]:
    return {row["sop_id"]: row for row in json.loads((DATA / "rules" / name).read_text())[key]}


def test_labels_match_the_contracts() -> None:
    for row in rows("golden/expected_outcomes.jsonl"):
        outcome = row["expected_outcome"]
        category = Category(outcome["category"])
        if category is Category.DISPUTE:
            DisputeType(outcome["subtype"])
        else:
            assert outcome["subtype"] is None


def test_expected_sops_exist_and_were_in_force() -> None:
    received = {
        r["fixture_id"]: r["app_request"]["received_at"] for r in rows("samples/emails.jsonl")
    }
    rules = catalog("sop_rules.json", "rules")
    for row in rows("golden/expected_outcomes.jsonl"):
        policy = row["expected_outcome"]["policy_retrieval"]
        for sop_id in policy["sop_ids"]:
            assert sop_id in rules
            assert policy["effective_date"] <= received[row["sample_id"]][:10]


def test_every_template_names_the_details_it_needs() -> None:
    for template in catalog("reply_templates.json", "templates").values():
        assert set(re.findall(r"\{(\w+)\}", template["text"])) == set(template["placeholders"])


def test_template_replies_have_a_template() -> None:
    templates = catalog("reply_templates.json", "templates")
    for row in rows("golden/expected_outcomes.jsonl"):
        outcome = row["expected_outcome"]
        if outcome["reply_decision"]["decision"] == "approved_template":
            assert outcome["policy_retrieval"]["sop_ids"][0] in templates


def test_every_dispute_type_has_a_policy_and_past_cases() -> None:
    index = json.loads((DATA / "rag/policies/policy_index.json").read_text())["policies"]
    policies = {p["policy_id"]: p for p in index}
    sops = catalog("sop_rules.json", "rules")
    history = rows("rag/history/history.jsonl")
    for past in history:
        assert past["sop_id"] in sops
        assert past["dispute_type"] == policies[past["policy_id"]]["dispute_type"]
    assert {p["dispute_type"] for p in index} == set(DisputeType)
    assert {h["dispute_type"] for h in history} == set(DisputeType)
    assert all((DATA / "rag/policies" / p["file"]).is_file() for p in index)


def test_emails_agree_with_the_order_records() -> None:
    records: dict[str, Any] = {}
    for world in rows("records/orders.jsonl"):
        assert world["case_id"] not in records  # one set of records for each case
        records[world["case_id"]] = world
    pairs = zip(
        rows("samples/emails.jsonl"), rows("golden/expected_outcomes.jsonl"), strict=True
    )
    for mail, outcome in pairs:
        world = records[outcome["case_id"]]
        for order_id in re.findall(r"ORD-\d{6}", mail["app_request"]["sanitized_text"]):
            assert world["order"]["order_id"] == order_id
        if mail["test_setup"]["fixture_family_id"].startswith("duplicate_charge"):
            assert len(world["payment_events"]) == 2


def test_the_held_out_emails_share_no_text_with_the_rest() -> None:
    test_ids = set((DATA / "golden/test_ids.txt").read_text().split())
    mails = rows("samples/emails.jsonl")
    held = {m["app_request"]["sanitized_text"] for m in mails if m["fixture_id"] in test_ids}
    rest = {m["app_request"]["sanitized_text"] for m in mails if m["fixture_id"] not in test_ids}
    assert len(test_ids) > 60 and not held & rest
