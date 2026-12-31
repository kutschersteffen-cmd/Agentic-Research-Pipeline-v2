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
from tests.test_theme_builder_api import _Model as api_model
from tests.test_theme_lab_run_settings import INDEX, approve_theme_version, six  # noqa: F401  (fixture)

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
    assert [r["companies"] for r in review.call("GET", f"{at(review.state)}/reviews")] == [None]  # the list of the Delivery tab: not known before the submit
    approve_list(review)
    assert [r["companies"] for r in review.call("GET", f"{at(review.state)}/reviews")] == [5]
    done = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")
    assert (done["state"], done["summary"]["before"], done["summary"]["after"]) == ("approved", 4, 5)
    export = review.call("POST", f"{at(review.state)}/export", {"audience": "internal"})
    assert sorted(r["company_id"] for r in export["rows"]) == ["A", "B", "C", "D", "E"]
    assert review.call("POST", f"{at(review.state)}/run", {"company_ids": ["A"]}, 409)["detail"] == "This list is kept in reviews. Start the next review first."
    stages = {c["company_id"] for c in review.call("GET", f"{at(review.state)}/stages")["companies"]}
    assert "F" not in stages


def test_the_first_list_stays_reachable_once_reviews_start(review):  # a clarification of AC-129: the delivered list is not lost to the table of quarters
    first = review.call("GET", f"{at(review.state)}/first-lists")
    assert [(f["version"], f["count"]) for f in first] == [(1, 4)]
    assert [m["status"] for m in first[0]["members"]] == ["stays"] * 4
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    again = review.call("GET", f"{at(review.state)}/first-lists")
    assert [(f["version"], f["count"]) for f in again] == [(1, 4)]  # the list of the approved review is a review's list, not a first one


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
    doc = ReviewStore(six.dsn).get(six.state["taxonomy_id"])
    [stored] = [a for a in doc.approved if doc.reviews[-1].base.names(a)]  # the list is kept in the document once, with the review pointing to it
    assert (stored.companies, stored.settings) == (None, None) and stored.version == 1
    assert review["state"] == "open" and review["base"]["count"] == 4


def test_two_starts_at_the_same_moment_leave_one_open_review(six, monkeypatch):  # AC-32
    import threading

    from arp.domains.rd_lab.theme_builder import reviews as reviews_module

    approved_base(six)
    both_checked = threading.Barrier(2, timeout=20)

    def wait_for_the_other(*_args, **_kwargs):  # each start has passed its check for an open review, none has added its own yet
        both_checked.wait()

    monkeypatch.setattr(reviews_module, "open_for_run", wait_for_the_other)
    answers = []

    def post(name: str) -> None:
        answers.append(six.http.post(f"/api/theme-builder{at(six.state)}/reviews", json={"name": name}).status_code)

    threads = [threading.Thread(target=post, args=(f"Q{n}",)) for n in (1, 2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(answers) == [201, 409]
    assert [r["state"] for r in six.call("GET", f"{at(six.state)}/reviews")] == ["open"]


def test_a_new_rating_counts_when_a_run_names_the_company_by_another_id(six):  # AC-61
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    with transaction(six.dsn) as session:
        resolve(session, [(IdScheme.ISIN, "DE000TESTG01"), (IdScheme.UNIVERSE, "GAM")], name="Gamma", allow_create=True)
    base = {"matches": [match(six, "isin_DE000TESTG01", "Low", "G1")], "applied": applied("isin_DE000TESTG01")}
    six.base_run = seed.seed_theme_run(six.runs, six.state["taxonomy_id"], [], approved_before=base)
    six.review = start(six)
    new_run(six, {"GAM": "High"}, index=("GAM",))
    change = shown(six)["GAM"]
    assert (change["change"], change["before"], change["after"]) == ("level", "Low", "High")
    assert {r["rating"] for r in ratings(six).values()} == {"High"}  # the draft shows the newest rating, not the lowest


def test_an_upload_from_after_the_cut_off_is_no_report_in_the_list_of_companies(six, monkeypatch, tmp_path):  # AC-28
    import datetime

    from sqlalchemy import update

    from arp.config import get_settings
    from arp.db.models import Document
    from arp.db.session import transaction

    monkeypatch.setattr(get_settings(), "documents_dir", tmp_path)
    with transaction(six.dsn) as session:  # E has only a report of 2027-03-05, stored, and its file is on disk
        session.execute(update(Document).where(Document.universe_id == "E").values(published_at=datetime.date(2027, 3, 5)))
    upload = tmp_path / "E" / "10-K" / "annual-report-2026.pdf"
    upload.parent.mkdir(parents=True)
    upload.write_bytes(b"%PDF")
    approved_base(six)
    six.call("PUT", f"{at(six.state)}/companies", {**INDEX, "sectors": ["Industrials"]})

    def action() -> tuple[str, str | None]:
        row = next(r for r in six.call("GET", f"{at(six.state)}/companies")["rows"] if r["company_id"] == "E")
        return row["action"], row["filing"]

    assert action()[0] == "read"
    six.review = start(six, cut_off="2027-02-26")
    assert action() == ("missing", None)


def test_a_submit_that_breaks_off_leaves_a_review_that_can_be_read_after_the_approval(review, monkeypatch):  # AC-13
    from arp.domains.rd_lab.theme_builder.reviews import Reviews

    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    frozen = Reviews.freeze

    def breaks(self, taxonomy, changes):
        raise RuntimeError("the second write fails")

    monkeypatch.setattr(Reviews, "freeze", breaks)
    with pytest.raises(RuntimeError):
        review.call("POST", f"{at(review.state)}/ratings-submit")
    monkeypatch.setattr(Reviews, "freeze", frozen)
    state = review.call("GET", at(review.state))
    review.user = BEN
    review.call("POST", f"{at(review.state)}/ratings-approve", {"submission": state["ratings"]["submission"]})
    done = review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")
    assert done["state"] == "approved" and {c["company_id"]: c["answer"] for c in done["changes"]} == {"A": "keep", "B": "accept", "D": "accept", "E": "accept", "F": "accept"}


def test_a_rating_from_a_report_after_the_cut_off_does_not_count_and_the_day_itself_does(six):  # AC-62, AC-85
    approved_base(six)
    six.review = start(six, cut_off="2027-02-26")
    seed.seed_theme_run(six.runs, six.state["taxonomy_id"], [
        match(six, "A", "None", "A2", "2027-03-05T10:00:00+00:00"), match(six, "B", "Medium", "B2", "2027-02-26T10:00:00+00:00"),
        match(six, "C", "None", "C2", "2027-02-25T00:00:00+00:00")], applied=applied("A", "B", "C", "D", "F"))
    changes = shown(six)
    assert {c: (v["change"], v["after"]) for c, v in changes.items()} == {"B": ("level", "Medium"), "C": ("leaves", "None")}
    assert ratings(six)["A"]["rating"] == "Low"  # the older rating, from a report filed by the cut-off, counts again


def test_the_cut_off_of_the_open_review_goes_to_a_run_and_a_repeated_run_keeps_its_own():  # AC-27, AC-29
    from types import SimpleNamespace

    from arp.api.routers.theme_builder import _cut_off

    def bench(opened_cut_off, run_params):
        reviews = SimpleNamespace(open_of=lambda _t: None if opened_cut_off == "none" else SimpleNamespace(cut_off=opened_cut_off))
        return SimpleNamespace(b=SimpleNamespace(reviews=reviews, runs_of=lambda _t: [SimpleNamespace(params=run_params)]), taxonomy=None)

    assert _cut_off(bench("2027-02-26", {}), retry=False).isoformat() == "2027-02-26"
    assert _cut_off(bench("none", {}), retry=False) is None and _cut_off(bench(None, {}), retry=False) is None
    assert _cut_off(bench("2027-02-26", {"cut_off": "2026-12-31"}), retry=True).isoformat() == "2026-12-31"
    assert _cut_off(bench("2027-02-26", {}), retry=True) is None


def test_a_start_is_refused_for_a_used_name(review):  # AC-18
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    assert review.call("POST", f"{at(review.state)}/reviews", {"name": "Q1 2027"}, 409)["detail"] == 'A review named "Q1 2027" exists.'


def test_a_start_is_refused_while_a_run_goes_and_for_a_version_nobody_approved(six):  # AC-19, AC-20
    approved_base(six)
    seed.seed_theme_run(six.runs, six.state["taxonomy_id"], [], status="running")
    assert six.call("POST", f"{at(six.state)}/reviews", {"name": "Q1"}, 409)["detail"] == "A run of this theme is going already. Wait until it is done, or stop it."


def test_a_start_on_a_version_nobody_approved_is_refused(six):  # AC-20
    approved_base(six)
    six.model = api_model([])
    draft = six.propose(six.call("POST", f"{at(six.state)}/versions", {"instruction": "More"}, 201))
    assert six.call("POST", f"{at(draft)}/reviews", {"name": "Q1"}, 409)["detail"] == "The theme is not approved yet."


def test_the_changes_are_fixed_by_the_submit_and_free_again_by_taking_the_ratings_back(review):  # AC-15, AC-16
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    submit(review)
    new_run(review, {"A": "None", "B": "Medium", "D": "High", "E": "High"})  # a later run changes D
    assert shown(review)["D"]["after"] == "Low"
    review.call("POST", f"{at(review.state)}/ratings-take-back")
    assert shown(review)["D"]["after"] == "High" and shown(review)["D"]["answer"] is None  # the answer was for the level of before


def test_a_cancel_gives_back_the_day_the_list_was_sent_and_a_review_of_a_later_version_leaves_the_first_list(six):  # AC-17, AC-58
    approved_base(six)
    key = (six.state["taxonomy_id"], six.state["version"])
    six.builder.change(*key, lambda r: setattr(r, "sent_at", "2026-12-01T09:00:00+00:00"))
    six.review = start(six)
    assert six.call("GET", at(six.state))["ratings"]["sent_at"] is None
    six.call("POST", f"{at(six.state)}/reviews/{six.review['review_id']}/cancel")
    assert six.call("GET", at(six.state))["ratings"]["sent_at"] == "2026-12-01T09:00:00+00:00"
    first, second = six.state, second_version(six)
    six.state = second
    six.review = start(six, name="Q2 2027")
    six.call("POST", f"{at(second)}/reviews/{six.review['review_id']}/cancel")
    assert six.call("GET", at(second))["ratings"]["state"] == "draft" and six.call("GET", at(first))["ratings"]["state"] == "approved"


def test_an_approved_list_keeps_its_companies_and_its_settings(review):  # AC-12, AC-13
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    entry = ReviewStore(review.dsn).get(review.state["taxonomy_id"]).approved[-1]
    assert entry.review_id == review.review["review_id"]
    assert {c["company_id"] for c in entry.companies} == {"A", "B", "C", "D", "E"} and set(entry.settings) == {"run", "links"}


def test_a_run_from_before_the_review_counts_even_with_a_report_after_the_cut_off(six):  # AC-62
    approved_base(six)
    seed.seed_theme_run(six.runs, six.state["taxonomy_id"], [match(six, "A", "None", "A2", "2027-03-05T10:00:00+00:00")],
                        created_at="2026-12-15T09:00:00+00:00", applied=applied("A", "B", "C", "D", "F"))
    six.review = start(six, cut_off="2027-02-26")
    assert (shown(six)["A"]["change"], shown(six)["A"]["after"]) == ("leaves", "None")


def test_a_change_to_a_review_that_ended_meanwhile_answers_409(review, monkeypatch):  # AC-32
    from arp.domains.rd_lab.theme_builder.reviews import Reviews

    base = f"{at(review.state)}/reviews/{review.review['review_id']}"
    review.call("POST", f"{base}/cancel")
    monkeypatch.setattr(Reviews, "ensure_changeable", lambda *_a, **_k: None)  # the check before the lock passed, then the review was cancelled
    assert review.call("PUT", base, {"leave_rule": "first"}, 409)["detail"] == "This review can no longer be changed."
    assert review.call("GET", base)["leave_rule"] == "second"


def test_a_review_keeps_only_a_reference_to_its_approved_list(review):  # AC-12
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    review.review = start(review, name="Q2 2027")
    doc = ReviewStore(review.dsn).get(review.state["taxonomy_id"])
    assert [r.base.model_dump() for r in doc.reviews] == [{"version": 1, "approved_at": a.approved_at} for r, a in zip(doc.reviews, doc.approved, strict=True)]
    assert len(doc.approved) == 2 and doc.reviews[1].base.names(doc.approved[1])  # the second review compares with the list the first one made
    assert review.call("GET", f"{at(review.state)}/reviews/{review.review['review_id']}")["base"]["count"] == 5


def test_a_run_started_in_a_review_gets_its_cut_off(six):  # AC-27
    approved_base(six)
    six.review = start(six, cut_off="2027-02-26")
    six.call("PUT", f"{at(six.state)}/companies", INDEX)
    six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    [run] = [r for r in six.runs.list_runs("theme") if r.params.get("cut_off")]
    assert run.params["cut_off"] == "2027-02-26"


def test_a_cancel_that_meets_an_approval_leaves_the_approved_list_alone(review, monkeypatch):  # AC-32
    from arp.domains.rd_lab.theme_builder.reviews import Reviews

    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    cancel = Reviews.cancel

    def approved_meanwhile(self, *args, **kwargs):  # the cancel was checked and is being worked out; the list is approved now
        approve_list(review)
        return cancel(self, *args, **kwargs)

    monkeypatch.setattr(Reviews, "cancel", approved_meanwhile)
    review.call("POST", f"{at(review.state)}/reviews/{review.review['review_id']}/cancel", status=409)
    assert levels(review)["B"] == ("Medium", False) and review.call("GET", at(review.state))["ratings"]["state"] == "approved"


def test_the_cancel_of_a_second_review_puts_back_the_list_the_first_one_approved(review):  # AC-17, AC-66
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)
    approved = levels(review)
    review.review = start(review, name="Q2 2027")
    review.call("POST", f"{at(review.state)}/reviews/{review.review['review_id']}/cancel")
    assert levels(review) == approved and approved["B"] == ("Medium", False)


def test_a_setting_that_came_later_is_no_change_of_the_settings(review):
    decide(review, {"A": "keep", "B": "accept", "D": "accept", "E": "accept"})
    approve_list(review)

    def without_the_later_ones(doc) -> None:
        run = doc.approved[-1].settings["run"]
        doc.approved[-1].settings = {**doc.approved[-1].settings, "run": {k: v for k, v in run.items() if k not in ("find_in", "near_words", "models", "whole_report")}}

    ReviewStore(review.dsn).change(review.state["taxonomy_id"], without_the_later_ones)
    review.review = start(review, name="Q2 2027")
    new_run(review, {"B": "High"})
    assert shown(review)["B"]["causes"] == ["same_report"]
