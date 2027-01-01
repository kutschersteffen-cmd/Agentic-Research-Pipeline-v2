"""Fields with several rows per company count in the gaps and go along with a hand-over (spec gaps-and-handover-of-rows)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from arp.argus.flows import ArgusFlow, FlowStore
from arp.domains.argus.projects.datasets import _repo
from arp.domains.argus.public import list_gaps
from arp.schemas.review import results_field_key
from tests.test_argus_project_setup import ESG, NOW, _decide, _field, _key, _ready, _run
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures

HEADER = "company_id,company,field,value,unit,status,page,quote,reviewer"
FIRST, SECOND = NOW + timedelta(minutes=1), NOW + timedelta(minutes=2)


def _policy(value="yes", **more) -> dict:
    """The plain field of the spec's project R, without a period."""
    return {**_field("f1", value, route="review"), "period_end": None, **more}


def _risk(name: str, value="high", *, end: str | None = "2025-12-31", basis: str | None = None, **more) -> dict:
    """A row of the field `risk`."""
    cited = {"citations": [{"doc_id": "d", "doc_type": "annual_report", "quote": f"about {name}", "page": 7, "grounded": True}]}
    return {**_field("f2", value, route="review"), "period_end": end, "basis": basis or f"object:{name.lower()}",
            **({} if basis else {"object_name": name}), **cited, **more}


class R:
    """The spec's project R: `esg__f1` is `policy`, `esg__f2` is `risk`."""

    def __init__(self, client, settings, run_store) -> None:  # noqa: F811
        self.client, self.settings, self.runs = client, settings, run_store
        self.a, self.b = _ready(client, settings)
        self.flows = FlowStore(settings.postgres_dsn, settings.runs_dir / "_flows")

    def run(self, run_id: str, fields: list[dict], *, started=FIRST, with_b: bool = False) -> None:
        empty = {"period_end": None}
        found = {self.a: fields} | ({self.b: [_field("f1", None) | empty, _field("f2", None) | empty]} if with_b else {})
        _run(self.runs, run_id, list(found), found, started=started)

    def decide(self, run_id: str, field: dict, decision: str = "approve", *, minute: int = 5, **more) -> None:
        key = results_field_key({"company_id": _key(self.a), "issuer_key": self.a}, field)
        _decide(self.runs, run_id, self.a, "", decision=decision, at=NOW + timedelta(minutes=minute), **{"item_key": key, **more})

    def gaps(self) -> dict:
        """The year, what is ready, and per company what is missing, without the zeros."""
        found = list_gaps("esg", None, self.runs, self.flows)
        names = {self.a: "A", self.b: "B"}
        return {"year": found.year, "ready": found.ready} | {names[g.company_id]: {
            k: v for k, v in g.model_dump().items() if k not in {"company_id", "company", "state"} and v} for g in found.gaps}

    def hand_over(self, **body) -> dict:
        answer = self.client.post(f"{ESG}/datasets", json=body)
        return answer.json() if answer.status_code == 201 else {"refused": answer.status_code, **answer.json()}

    def matrix(self, **params) -> dict:
        return self.client.get(f"{ESG}/matrix", params=params).json()


BIAS, OUTAGE, PRIVACY = _risk("Bias"), _risk("Outage"), _risk("Privacy")


@pytest.fixture
def empty(client, settings, run_store) -> R:  # noqa: F811
    return R(client, settings, run_store)


@pytest.fixture
def r(empty) -> R:
    empty.run("r1", [_policy(), BIAS, OUTAGE, PRIVACY], with_b=True)
    return empty


@pytest.fixture
def decided(r) -> R:
    """AC-2: everything decided, one row rejected."""
    for field in (_policy(), BIAS, OUTAGE):
        r.decide("r1", field)
    r.decide("r1", PRIVACY, "reject", reason_code="wrong_value")
    return r


def test_open_rows_count_one_by_one(r):  # AC-1, AC-15, AC-31
    assert r.gaps() == {"year": 2025, "ready": 0, "A": {"waiting": 4}, "B": {"nothing_found": 2}}
    assert r.matrix()["hand_over"] == []
    assert r.hand_over() == {"refused": 409, "detail": "No approved value to hand over."}


def test_approved_rows_are_ready_and_go_along(decided):  # AC-2, AC-10, AC-12, AC-16, AC-24
    assert decided.gaps() == {"year": 2025, "ready": 3, "B": {"nothing_found": 2}}
    matrix = decided.matrix()
    assert matrix["hand_over"] == [{"year": 2025, "approved": 3, "not_disclosed": 0, "open": 2}]
    assert decided.matrix(years=1)["hand_over"] == matrix["hand_over"]
    assert [(c["field_id"], c["value"]) for c in matrix["cells"] if c["value"] is not None] == [("esg__f1", "yes")]
    dataset = decided.hand_over()
    assert (dataset["year"], dataset["counts"]) == (2025, {"approved": 3, "not_disclosed": 0, "open": 2})
    shown = [(v["field_id"], v["item"], v["basis"], v["page"], v["quote"], v["reviewer"]) for v in dataset["values"]]
    assert shown == [("esg__f1", None, None, None, None, "Ana"), ("esg__f2", "Bias", "object:bias", 7, "about Bias", "Ana"),
                     ("esg__f2", "Outage", "object:outage", 7, "about Outage", "Ana")]
    header, *lines = decided.client.get(f"{ESG}/datasets/1.csv").text.splitlines()
    assert header == f"{HEADER},item,basis" and [line.rsplit(",", 2)[1:] for line in lines] == [["", ""], ["Bias", "object:bias"], ["Outage", "object:outage"]]
    results = decided.client.get(f"{ESG}/results").json()
    assert results["year"] == 2025 and [list(row["values"]) for row in results["rows"]][0] == ["esg__f1"]
    assert "high" not in decided.client.get(f"{ESG}/results.csv").text


def test_a_row_confirmed_as_not_disclosed(r):  # AC-3, AC-21
    r.decide("r1", BIAS)
    r.decide("r1", OUTAGE, "reject", reason_code="not_disclosed")
    assert r.gaps() == {"year": 2025, "ready": 1, "A": {"waiting": 2, "not_disclosed": 1}, "B": {"nothing_found": 2}}
    r.decide("r1", _policy())
    dataset = r.hand_over()
    assert dataset["counts"] == {"approved": 2, "not_disclosed": 1, "open": 3}
    assert [(v["value"], v["status"]) for v in dataset["values"] if v["item"] == "Outage"] == [(None, "not_disclosed")]


def test_without_a_standing_row_the_field_counts_as_before(r):  # AC-4
    for field in (BIAS, OUTAGE, PRIVACY):
        r.decide("r1", field, "reject", reason_code="wrong_value")
    assert r.gaps()["A"] == {"waiting": 1, "nothing_found": 1}


def test_rows_accepted_by_arp_and_rows_without_a_value(empty):  # AC-5, decision 3
    empty.run("r1", [_policy(), BIAS, _risk("Outage", route="auto_accept"), _risk("Fraud", None, route="auto_accept")])
    assert empty.gaps()["A"] == {"waiting": 2, "not_approved": 1}


def test_the_single_miss_of_a_field_with_rows_does_not_count(empty):  # decisions 3 and 5
    miss = _field("f2", None)
    empty.run("r1", [_policy(), BIAS, miss])
    empty.decide("r1", miss, "reject", reason_code="not_disclosed")
    empty.decide("r1", BIAS)
    assert empty.gaps()["A"] == {"waiting": 1}
    dataset = empty.hand_over()
    assert dataset["counts"] == {"approved": 1, "not_disclosed": 0, "open": 3} and [v["item"] for v in dataset["values"]] == ["Bias"]


def test_a_value_without_a_period_takes_the_year_its_run_names_most(empty):  # AC-6, AC-7
    ahead = f"{NOW.year + 3}-12-31"
    empty.run("r1", [_policy(), _risk("A"), _risk("B", end="2024-12-31"), *(_risk(n, end=ahead) for n in "CDE")])
    empty.decide("r1", _policy())
    assert [(c["field_id"], c["year"]) for c in empty.matrix()["cells"]] == [("esg__f1", 2025)]


def test_the_year_of_a_value_without_a_period_falls_back_as_before(empty):  # AC-8, AC-9
    empty.run("r1", [_policy()])
    assert [c["year"] for c in empty.matrix()["cells"]] == [NOW.year - 1]
    empty.run("r2", [_policy(), BIAS], started=SECOND)
    empty.flows.save(ArgusFlow(flow_id="f1", created_at="t", updated_at="t", started_by="u", started_by_name="U", run_id="r2", reporting_year=2024))
    assert 2024 in [c["year"] for c in empty.matrix()["cells"]] and 2025 not in [c["year"] for c in empty.matrix()["cells"]]


def test_one_approved_row_leaves_the_rest_open(r):  # AC-11
    r.decide("r1", BIAS)
    assert r.hand_over()["counts"] == {"approved": 1, "not_disclosed": 0, "open": 5}


def test_a_dataset_without_a_row_keeps_its_header(r):  # AC-13
    r.decide("r1", _policy())
    assert len(r.hand_over()["values"]) == 1
    assert r.client.get(f"{ESG}/datasets/1.csv").text.split("\r\n")[0] == HEADER


def test_a_project_of_row_fields_alone_has_a_year(empty):  # AC-14, AC-34
    empty.run("r1", [BIAS, OUTAGE, _risk("Old", end="2024-12-31")])
    empty.decide("r1", BIAS)
    assert (empty.gaps()["year"], empty.matrix()["default_year"]) == (2025, 2025)
    dataset = empty.hand_over()
    assert (dataset["year"], [v["item"] for v in dataset["values"]]) == (2025, ["Bias"])
    assert empty.client.get(f"{ESG}/results").json()["year"] is None


def test_a_newer_run_keeps_decided_rows_and_replaces_open_ones(decided):  # AC-17, AC-19
    newer = _risk("Bias", "low")
    decided.run("r2", [newer, OUTAGE, _risk("Theft")], started=SECOND)
    assert decided.gaps() == {"year": 2025, "ready": 3, "A": {"waiting": 1}, "B": {"nothing_found": 2}}
    decided.decide("r2", newer, minute=9)
    assert [(v["value"], v["run_id"]) for v in decided.hand_over()["values"] if v["item"] == "Bias"] == [("low", "r2")]


def test_open_rows_of_an_older_run_are_gone(r):  # AC-18
    r.run("r2", [_risk("Theft")], started=SECOND)
    assert r.gaps()["A"] == {"waiting": 2}


def test_the_row_decided_last_stands_whatever_its_run(empty):  # AC-29
    newer = _risk("Bias", "low")
    empty.run("r1", [BIAS])
    empty.run("r2", [newer], started=SECOND)
    empty.decide("r2", newer, minute=5)
    empty.decide("r1", BIAS, minute=6)
    assert [(v["item"], v["value"]) for v in empty.hand_over()["values"]] == [("Bias", "high")]


@pytest.mark.parametrize(("basis", "item"), [("segment:Cloud", "Cloud"), ("action:x", "x")])
def test_every_kind_of_row_counts(empty, basis, item):  # AC-20, AC-30
    rows = [_risk("", basis=basis), _risk("", basis=f"{basis} 2")]
    empty.run("r1", rows)
    for row in rows:
        empty.decide("r1", row)
    assert empty.gaps()["ready"] == 2
    assert [v["item"] for v in empty.hand_over()["values"]] == [item, f"{item} 2"]


def test_a_dataset_stored_before_reads_as_it_was(r):  # AC-22
    r.decide("r1", _policy())
    r.hand_over()
    text = r.client.get(f"{ESG}/datasets/1.csv").text
    stored = _repo(r.settings).get("esg:1")
    for value in stored["values"]:
        del value["item"], value["basis"]
    _repo(r.settings).put("esg:1", stored)
    assert [(v["item"], v["basis"]) for v in r.client.get(f"{ESG}/datasets/1").json()["values"]] == [(None, None)]
    assert r.client.get(f"{ESG}/datasets/1.csv").text == text


def test_a_decided_row_without_a_period_covers_the_dated_one(empty):  # AC-28
    undated = _risk("Bias", end=None)
    empty.run("r1", [undated, _policy(period_end="2025-12-31")])
    empty.decide("r1", undated)
    empty.run("r2", [BIAS, _policy(period_end="2025-12-31")], started=SECOND)
    assert empty.gaps()["ready"] == 1 and empty.gaps()["A"] == {"waiting": 1}


def test_two_periods_of_a_year_are_one_row(empty):  # AC-35
    june = _risk("Bias", end="2025-06-30")
    empty.run("r1", [june, BIAS])
    empty.decide("r1", june)
    assert empty.gaps()["ready"] == 1 and empty.gaps()["A"] == {"nothing_found": 1}


def test_the_year_with_an_approved_value_is_offered_beside_the_default(empty):  # AC-32
    old = _policy(period_end="2024-12-31")
    empty.run("r1", [old, _policy(period_end="2025-12-31"), _field("f2", 3)])
    empty.decide("r1", old)
    matrix = empty.matrix()
    assert matrix["default_year"] == 2025 and [(y["year"], y["approved"]) for y in matrix["hand_over"]] == [(2024, 1)]
