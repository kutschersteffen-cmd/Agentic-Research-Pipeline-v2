"""Spec theme-lab-quarterly-review, slice 1: the review of a list against the last approved one. Real Postgres; the runs are seeded, no model."""

# ruff: noqa: F811  (the fixtures `six` and `env` are imported and used as arguments)
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from arp.api.auth import authorize
from arp.api.main import app
from arp.core.auth import Principal
from arp.domains.rd_lab.theme_builder.review_store import ReviewStore
from tests.test_theme_builder_api import ANA, BEN, VIC, at, env  # noqa: F401  (fixture)
from tests.test_theme_lab_run_settings import approve_theme_version, six  # noqa: F401  (fixture)

_SEED = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SEED)
_SEED.loader.exec_module(seed)

TIER = {"High": "pure_play", "Medium": "significant", "Low": "minor", "None": "none"}
DAY = "2026-03-01T10:00:00+00:00"


def match(lab, company: str, tier: str, doc: str, published: str = DAY) -> dict:
    activity = lab.taxonomies.get(lab.state["taxonomy_id"], lab.state["version"]).theme.activities[0]
    return {"company_id": company, "name": company, "activity_id": activity.activity_id, "activity_name": activity.name, "exposure_estimate": TIER[tier],
            "report": {"doc_id": doc, "title": f"Report {doc}", "published_at": published}}


def applied(*ids: str) -> dict:
    return {"companies": [{"company_id": c, "name": c} for c in ids]}


def approved_base(lab, **keys) -> None:
    """The last approved list: A, B, C and F Low, D None, all from a report of their own."""
    base = {"matches": [match(lab, c, t, f"{c}1") for c, t in (("A", "Low"), ("B", "Low"), ("C", "Low"), ("D", "None"), ("F", "Low"))],
            "applied": applied("A", "B", "C", "D", "F"), **keys}
    lab.base_run = seed.seed_theme_run(lab.runs, lab.state["taxonomy_id"], [], approved_before=base)


def new_run(lab, rows: dict[str, str], index: tuple[str, ...] = ("A", "B", "C", "D", "E"), **docs) -> dict:
    """A finished run after the base, each company from a new report."""
    matches = [match(lab, c, t, docs.get(c, f"{c}2")) for c, t in rows.items()]
    return seed.seed_theme_run(lab.runs, lab.state["taxonomy_id"], matches, applied=applied(*index))


def start(lab, **body) -> dict:
    return lab.call("POST", f"{at(lab.state)}/reviews", {"name": "Q1 2027", **body}, 201)


@pytest.fixture
def review(six):
    """The review "Q1 2027" with the rule `second`: A leaves, B changes its level, D and E join, F leaves by itself, C was not read again."""
    approved_base(six)
    six.review = start(six)
    new_run(six, {"A": "None", "B": "Medium", "D": "Low", "E": "High"})
    return six


def shown(lab) -> dict[str, dict]:
    return {c["company_id"]: c for c in lab.call("GET", f"{at(lab.state)}/reviews/{lab.review['review_id']}")["changes"]}


def test_the_changes_of_a_review_come_from_the_base_and_the_new_ratings(review):  # AC-1, AC-2, AC-3
    changes = shown(review)
    assert {c: v["change"] for c, v in changes.items()} == {"A": "leaves", "B": "level", "D": "joins", "E": "joins", "F": "leaves"}
    assert {c: v["causes"] for c, v in changes.items()} == {
        "A": ["new_report"], "B": ["new_report"], "D": ["new_report"], "E": ["new_in_index"], "F": ["left_index"]}
    assert {c: v["suggestion"] for c, v in changes.items() if c != "F"} == {"A": "keep", "B": "accept", "D": "accept", "E": "accept"}
    assert (changes["F"]["automatic"], changes["F"]["answer"], changes["A"]["answer"]) == (True, "accept", None)


def put(lab, **body) -> dict:
    return lab.call("PUT", f"{at(lab.state)}/reviews/{lab.review['review_id']}", body)


def decide(lab, answers: dict, status: int = 200):
    return lab.call("POST", f"{at(lab.state)}/reviews/{lab.review['review_id']}/decide", {"answers": answers}, status)


def ratings(lab) -> dict[str, dict]:
    return {r["company_id"]: r for r in lab.call("GET", f"{at(lab.state)}/ratings")}


def levels(lab) -> dict[str, tuple[str, bool]]:
    return {c: (r["rating"], r["kept"]) for c, r in ratings(lab).items()}


def accept_suggestions(lab) -> None:
    decide(lab, {c: v["suggestion"] for c, v in shown(lab).items() if not v["automatic"] and v["suggestion"]})


def approve_list(lab) -> None:
    lab.user = ANA
    lab.call("POST", f"{at(lab.state)}/ratings-submit")
    state = lab.call("GET", at(lab.state))
    lab.user = BEN
    lab.call("POST", f"{at(lab.state)}/ratings-approve", {"submission": state["ratings"]["submission"]})
    lab.user = ANA


def test_the_rule_of_leaving_changes_the_suggestion(review):  # AC-4, AC-5
    assert put(review, leave_rule="first")["changes"][0]["suggestion"] == "accept"
    assert next(c for c in put(review, leave_rule="ask")["changes"] if c["company_id"] == "A")["suggestion"] is None


def test_every_change_but_the_automatic_one_has_to_be_decided_before_the_submit(review):  # AC-6
    assert review.call("POST", f"{at(review.state)}/ratings-submit", status=409)["detail"] == "4 changes of the review are still to decide."
    decide(review, {"A": "keep", "B": "accept", "D": "accept"})
    assert review.call("POST", f"{at(review.state)}/ratings-submit", status=409)["detail"] == "1 change of the review is still to decide."


def test_the_list_shows_the_answers_and_a_kept_company_is_the_row_of_the_base(review):  # AC-7, AC-8, AC-9, AC-31
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    assert levels(review) == {"A": ("Low", True), "B": ("Medium", False), "C": ("Low", False), "D": ("Low", False), "E": ("High", False)}
    stages = {c["company_id"]: c for c in review.call("GET", f"{at(review.state)}/stages")["companies"]}
    assert (stages["A"]["outcome"], "F" in stages) == ("Low", False)
    decide(review, {"A": None})
    assert levels(review)["A"] == ("None", False)
    decide(review, {"D": "keep"})
    assert levels(review)["D"] == ("None", True)
    stages = {c["company_id"]: c for c in review.call("GET", f"{at(review.state)}/stages")["companies"]}
    assert (stages["D"]["stopped_at"], stages["D"]["reason"], stages["D"]["detail"]) == ("theme", "kept_out", "It is not taken up in this review.")


def test_a_correction_of_a_kept_row(review):  # AC-10, AC-55
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    review.call("POST", f"{at(review.state)}/ratings/A/correction", {"rating": "Medium", "reason": "Read again"})
    change = shown(review)["A"]
    assert (change["change"], change["after"], change["answer"]) == ("level", "Medium", None)


def test_a_kept_row_corrected_to_the_level_of_the_draft_is_an_accepted_change(review):  # AC-55
    decide(review, {"A": "keep"})
    review.call("POST", f"{at(review.state)}/ratings/A/correction", {"rating": "None", "reason": "It left"})
    row = ratings(review)["A"]
    assert (row["rating"], row["kept"], row["correction"]) == ("None", False, None)
    assert shown(review)["A"]["answer"] == "accept"


def test_the_approved_review_is_the_list_and_the_next_run_needs_the_next_review(review):  # AC-11, AC-12, AC-13, AC-63
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    done = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")
    assert (done["state"], done["summary"]["before"], done["summary"]["after"]) == ("approved", 4, 5)
    export = review.call("POST", f"{at(review.state)}/export", {"audience": "internal"})
    assert sorted(r["company_id"] for r in export["rows"]) == ["A", "B", "C", "D", "E"]
    assert review.call("POST", f"{at(review.state)}/run", {"company_ids": ["A"]}, 409)["detail"] == "This list is kept in reviews. Start the next review first."
    stages = {c["company_id"] for c in review.call("GET", f"{at(review.state)}/stages")["companies"]}
    assert "F" not in stages


def submit(lab) -> dict:
    lab.call("POST", f"{at(lab.state)}/ratings-submit")
    return lab.call("GET", at(lab.state))


def test_a_second_review_suggests_to_let_a_company_go_that_the_first_one_kept(review):  # AC-14
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    review.review = start(review, name="Q2 2027")
    new_run(review, {"A": "None"}, A="A3")
    assert shown(review)["A"]["suggestion"] == "accept"


def test_ratings_sent_back_can_be_decided_again_and_a_submitted_review_cannot_be_changed(review):  # AC-15, AC-16
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    state = submit(review)
    base = f"{at(review.state)}/reviews/{review.review['review_id']}"
    refused = [review.call("PUT", base, {"leave_rule": "first"}, 409), review.call("POST", f"{base}/decide", {"answers": {"A": "accept"}}, 409),
               review.call("POST", f"{base}/cancel", status=409)]
    assert {r["detail"] for r in refused} == {"This review can no longer be changed."}
    review.user = BEN
    review.call("POST", f"{at(review.state)}/ratings-send-back", {"submission": state["ratings"]["submission"], "reason": "Look again"})
    review.user = ANA
    decide(review, {"A": "accept"})
    assert levels(review)["A"] == ("None", False)


def test_a_cancelled_review_puts_the_approved_list_back(review):  # AC-17, AC-57, AC-79
    decide(review, {"A": "keep", "B": "accept"})
    review.call("POST", f"{at(review.state)}/reviews/{review.review['review_id']}/cancel")
    assert levels(review) == {"A": ("Low", False), "B": ("Low", False), "C": ("Low", False), "D": ("None", False), "F": ("Low", False)}
    assert review.call("GET", at(review.state))["ratings"]["state"] == "approved"
    export = review.call("POST", f"{at(review.state)}/export", {"audience": "internal"})
    assert sorted(r["company_id"] for r in export["rows"]) == ["A", "B", "C", "F"]
    assert start(review)["state"] == "open"  # AC-56: the name of a cancelled review is free again


def test_the_refusals_of_a_start(review):  # AC-18, AC-19, AC-20
    assert review.call("POST", f"{at(review.state)}/reviews", {"name": "Q2 2027"}, 409)["detail"] == 'The review "Q1 2027" is still open.'
    assert decide(review, {"C": "accept"}, 422) and decide(review, {"F": "accept"}, 422)


def test_a_theme_without_an_approved_list_has_nothing_to_compare_with(six):  # AC-19
    assert six.call("POST", f"{at(six.state)}/reviews", {"name": "Q1 2027"}, 409)["detail"] == "There is no approved list to compare with."
    assert six.call("GET", at(six.state))["reviews"] == "none"


def test_the_filter_the_fixed_report_and_the_waiting(six):  # AC-23, AC-24, AC-25, AC-26
    approved_base(six)
    six.review = start(six)
    matches = [match(six, "A", "None", "A2"), match(six, "C", "None", "C1"), match(six, "E", "High", "E2")]
    seed.seed_theme_run(six.runs, six.state["taxonomy_id"], matches, applied={"companies": [
        {"company_id": "A", "name": "A"}, {"company_id": "B", "name": "B", "left_out_by": "sector"}, {"company_id": "C", "name": "C"},
        {"company_id": "D", "name": "D"}, {"company_id": "E", "name": "E"}]})
    changes = shown(six)
    assert changes["B"]["causes"] == ["filters"] and changes["B"]["reason"] == "Your filters leave it out."
    assert (changes["B"]["suggestion"], changes["C"]["causes"]) == ("accept", ["same_report"])


def second_version(lab) -> dict:
    """Version 2 of the theme, approved; `lab.state` stays version 1."""
    return approve_theme_version(lab, lab.state)


def test_a_review_on_another_version_compares_with_the_list_of_the_first(six):  # AC-21, AC-22, AC-58, AC-59, AC-60, AC-76
    approved_base(six)
    first, second = six.state, second_version(six)
    six.state = second
    six.review = start(six)
    changes = shown(six)
    assert {c: (v["change"], v["causes"], v["suggestion"]) for c, v in changes.items()} == {
        c: ("leaves", ["theme", "not_read"], None) for c in "ABCF"}
    six.state = first
    assert six.call("GET", f"{at(first)}/reviews/{six.review['review_id']}", status=404)["detail"] == "Review not found"
    assert six.call("POST", f"{at(first)}/run", {"company_ids": ["A"]}, 409)["detail"] == 'The review "Q1 2027" works on version 2.'
    six.state = second
    seed.seed_theme_run(six.runs, second["taxonomy_id"], [match(six, "D", "High", "D2")], version=2, applied=applied("A", "B", "C", "D", "F"))
    decide(six, {"A": "keep", "B": "accept", "C": "accept", "F": "accept", "D": "accept"})
    approve_list(six)
    export = six.call("POST", f"{at(second)}/export", {"audience": "internal"})
    assert sorted(r["company_id"] for r in export["rows"]) == ["A", "D"]


def test_a_review_waits_for_ratings_that_wait_for_approval(six):  # AC-76
    approved_base(six)
    second = second_version(six)
    seed.seed_theme_run(six.runs, second["taxonomy_id"], [match(six, "D", "High", "D2")], version=2, applied=applied("D"))
    six.state = second
    submit(six)
    six.state = {**second, "version": 1}
    assert six.call("POST", f"{at(six.state)}/reviews", {"name": "Q1 2027"}, 409)["detail"] == "The ratings of version 2 wait for approval. Finish that first."


def test_a_viewer_reads_and_cannot_start_change_decide_or_cancel(review):  # AC-30
    base = f"{at(review.state)}/reviews/{review.review['review_id']}"
    app.dependency_overrides.pop(authorize, None)  # the real router-level check, as in test_auth.py
    review.user = Principal(user_id="vi", name="Vi", role="viewer")
    assert review.call("GET", base)["state"] == "open"
    for method, path, body in (("POST", f"{at(review.state)}/reviews", {"name": "Q9"}), ("PUT", base, {"due": "2027-03-31"}),
                               ("POST", f"{base}/decide", {"answers": {}}), ("POST", f"{base}/cancel", None)):
        review.call(method, path, body, 403)


def test_another_index_that_is_not_applied_changes_nothing(review):  # AC-49
    before = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["changes"]
    review.call("PUT", f"{at(review.state)}/companies", {"source_id": "index:H2", "regions": ["Europe"]})
    assert review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["changes"] == before


def test_a_second_review_before_any_run_has_no_company_that_left_the_index(review):  # AC-50
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    review.review = start(review, name="Q2 2027")
    assert "F" not in ratings(review) and "F" not in shown(review)


def test_the_summary_counts_what_is_decided_and_what_is_not(review):  # AC-65, AC-67, AC-80
    summary = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["summary"]
    assert (summary["before"], summary["joins"], summary["leaves"], summary["levels"], summary["unchanged"], summary["after"]) == (
        4, {"accepted": 0, "open": 2}, {"accepted": 1, "open": 1}, {"accepted": 0, "open": 1}, 1, 4)
    accept_suggestions(review)
    summary = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["summary"]
    assert (summary["joins"]["accepted"], summary["leaves"], summary["after"], summary["waiting"]) == (2, {"accepted": 1, "open": 0}, 5, 0)
    members = {m["company_id"]: m["status"] for m in review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["members"]}
    assert members == {"A": "kept", "B": "level", "C": "stays", "D": "joins", "E": "joins", "F": "leaves"}  # AC-42


def test_a_company_named_by_its_isin_and_by_its_ticker_is_one_change(six):  # AC-61
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    with transaction(six.dsn) as session:
        resolve(session, [(IdScheme.ISIN, "DE000TESTG01"), (IdScheme.UNIVERSE, "GAM")], name="Gamma", allow_create=True)
    base = {"matches": [match(six, "isin_DE000TESTG01", "Low", "G1")], "applied": applied("isin_DE000TESTG01")}
    six.base_run = seed.seed_theme_run(six.runs, six.state["taxonomy_id"], [], approved_before=base)
    six.review = start(six)
    new_run(six, {"GAM": "None"}, index=("GAM",))
    changes = shown(six)
    assert list(changes) == ["GAM"] and (changes["GAM"]["change"], changes["GAM"]["suggestion"]) == ("leaves", "keep")
    decide(six, {"GAM": "keep"})
    assert levels(six) == {"GAM": ("Low", True)}
    assert shown(six)["GAM"]["answer"] == "keep"


def test_a_list_approved_before_the_reviews_has_no_companies_or_settings(six):  # AC-66
    approved_base(six)
    ReviewStore(six.dsn).change(six.state["taxonomy_id"], lambda doc: doc.approved.clear())  # the list is only in the workspace, as before
    review = start(six)
    stored = ReviewStore(six.dsn).get(six.state["taxonomy_id"]).reviews[-1].base
    assert (stored.companies, stored.settings) == (None, None) and stored.version == 1
    assert review["state"] == "open" and review["base"]["count"] == 4
