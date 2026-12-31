"""The rule fields: evidence, approver, reply allowed and effective date."""

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from langchain_core.documents import Document

from app.core.identity import Role
from app.core.settings import get_settings
from app.modules.decisions import service as decisions
from app.modules.records import repository as records
from app.modules.retrieval import dense
from app.modules.retrieval.schemas import SopHit, SopSearchResult
from app.modules.triage.schemas import Analysis, Category, DisputeType, Entity, EntityName, Priority

DATA = Path(__file__).resolve().parents[2] / "dataset"
RULES = json.loads((DATA / "rules/sop_rules.json").read_text())["rules"]


@pytest.fixture(autouse=True)
def orders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "orders.db"))
    monkeypatch.setenv("DATA_DIR", str(DATA))
    get_settings.cache_clear()
    records.build(str(tmp_path / "orders.db"), str(DATA / "records/orders.jsonl"))
    yield
    get_settings.cache_clear()


def test_every_rule_is_complete() -> None:
    for rule in RULES:
        assert rule["approver_role"] in {role.value for role in Role}, rule["sop_id"]
        assert rule["allowed_actions"] and rule["required_evidence"], rule["sop_id"]
        needed = set(rule.get("needs_one_of", []))
        assert needed <= {name.value for name in EntityName}, rule["sop_id"]


def recommend(*entities: tuple[str, str]) -> decisions.Recommendation:
    analysis = Analysis(
        category=Category.DISPUTE,
        dispute_type=DisputeType.ITEM_ISSUE,
        priority=Priority.MEDIUM,
        entities=[Entity(name=n, value=v, quote=v, source_id="e") for n, v in entities],
        missing_facts=[],
        summary="Damaged item",
        confidence=1,
        uncertain=False,
    )
    hit = SopHit(sop_id="SOP-CLAIM-06", version="1.0", section="", excerpt="", score=0.9)
    return decisions.recommend(analysis, SopSearchResult(status="matched", hits=[hit]))


def test_without_the_reference_the_case_needs_information() -> None:
    result = recommend()
    assert (result.status, result.action_code) == ("NEEDS_INFORMATION", None)
    assert result.reason == "Ask the customer for: order id"
    assert result.evidence and result.approver_role == "dispute_resolution_officer"


def test_an_order_we_do_not_have_is_questioned() -> None:
    assert "not in our records" in recommend(("order_id", "ORD-1")).reason


def test_with_a_known_order_the_case_is_ready() -> None:
    result = recommend(("order_id", "ORD-900001"))
    assert result.status == "READY_FOR_REVIEW" and result.action_code


class Store:
    def __init__(self, effective: str) -> None:
        metadata = {"doc_id": "SOP", "effective_from": effective}
        self.found = [(Document(page_content="", metadata=metadata), 0.1)]

    def similarity_search_by_vector_with_relevance_scores(self, *_: object, **__: object) -> object:
        return self.found


@pytest.mark.parametrize(("effective", "found"), [("2026-01-01", 1), ("2999-01-01", 0)])
def test_a_rule_is_searched_only_once_it_is_in_effect(effective: str, found: int) -> None:
    assert effective == "2999-01-01" or effective <= date.today().isoformat()
    _, documents = dense.best(Store(effective), [], "x", limit=3)  # type: ignore[arg-type]
    assert len(documents) == found


def test_every_outcome_in_the_rules_file_can_be_used() -> None:
    book = json.loads((DATA / "rules/sop_rules.json").read_text())
    rules = {rule["sop_id"]: rule for rule in book["rules"]}
    assert set(book["unauthorised_payment"].values()) <= set(rules)
    for rule in rules.values():
        for outcome in rule.get("outcomes", []):
            assert outcome.get("when") is None or outcome["when"] in decisions.CHECKS
            if "use" in outcome:
                assert outcome["use"] in rules
            else:
                assert outcome["action"] in rule["allowed_actions"]


@pytest.mark.parametrize("found_first", ["SOP-REF-03", "SOP-REF-05"])
def test_a_part_refund_asks_for_the_difference(found_first: str) -> None:
    analysis = Analysis(
        category=Category.DISPUTE,
        dispute_type=DisputeType.REFUND_OVERDUE,
        priority=Priority.MEDIUM,
        entities=[Entity(name="order_id", value="ORD-900001", quote="x", source_id="m1")],
        missing_facts=[],
        summary="Part of a refund arrived",
        confidence=1,
        uncertain=False,
        partial_refund=True,
    )
    hit = SopHit(sop_id=found_first, version="1.0", section="", excerpt="", score=0.9)
    result = decisions.recommend(analysis, SopSearchResult(status="matched", hits=[hit]))
    assert (result.action_code, result.source_ids) == ("request_adjustment", ["SOP-REF-05"])
