"""Theme Lab: the page a theme waits on, one case for each line of the table `next_step` in spec theme-lab-three-pages (AC-40)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from arp.domains.rd_lab.theme_builder.overview import RatingsSummary, _next_of_approved, _next_of_draft
from arp.domains.rd_lab.theme_builder.reviews import OpenReview, ReviewInfo
from arp.schemas.common import JobStatus

NO_REVIEW = ReviewInfo(reviews="none", open_review=None, last_approved=None)
CAN_START = ReviewInfo(reviews="can_start", open_review=None, last_approved=None)
OPEN = ReviewInfo(reviews="open", open_review=OpenReview.model_construct(name="Q1"), last_approved=None)


def _ratings(state: str = "draft", unclear: int = 0, unclear_levels: int = 0, sent_at: str | None = None) -> RatingsSummary:
    return RatingsSummary(state=state, rated=3, unclear=unclear, unclear_levels=unclear_levels, sent_at=sent_at)  # type: ignore[arg-type]


def _run(status: JobStatus):
    return SimpleNamespace(status=status)


def _step(*, run=None, ratings=None, new_filings=0, has_result=True, review=NO_REVIEW, undecided=0, index_chosen=True) -> str:
    return _next_of_approved(run, ratings or _ratings(), new_filings, has_result, review, undecided, index_chosen)[0]


@pytest.mark.parametrize(
    ("line", "case", "expected"),
    [
        ("delivery: the ratings wait for approval", dict(run=_run(JobStatus.COMPLETED), ratings=_ratings("in_review")), "delivery"),
        ("run: the newest run is going", dict(run=_run(JobStatus.RUNNING)), "run"),
        ("run: pending", dict(run=_run(JobStatus.PENDING)), "run"),
        ("run: stopped", dict(run=_run(JobStatus.CANCELLED)), "run"),
        ("run: failed", dict(run=_run(JobStatus.FAILED)), "run"),
        ("changes: a review is open with undecided changes", dict(run=_run(JobStatus.COMPLETED), review=OPEN, undecided=2), "changes"),
        ("changes: a review can start and a company has a new filing", dict(run=_run(JobStatus.COMPLETED), review=CAN_START, new_filings=1), "changes"),
        ("companies: no index is chosen", dict(index_chosen=False), "companies"),
        ("search: there is no run", dict(), "search"),
        ("search: a company has a new filing", dict(run=_run(JobStatus.COMPLETED), new_filings=1), "search"),
        ("review: a company is unclear", dict(run=_run(JobStatus.COMPLETED), ratings=_ratings(unclear=2)), "review"),
        ("review: a level is unclear", dict(run=_run(JobStatus.COMPLETED), ratings=_ratings(unclear_levels=1)), "review"),
        ("delivery: else", dict(run=_run(JobStatus.COMPLETED)), "delivery"),
    ],
)
def test_ac40_each_line_of_the_table(line: str, case: dict, expected: str) -> None:
    assert _step(**case) == expected, line


def test_ac40_the_first_line_that_fits_wins() -> None:
    both = dict(run=_run(JobStatus.RUNNING), ratings=_ratings("in_review", unclear=1), index_chosen=False)
    assert _step(**both) == "delivery"  # waiting for approval comes before a run that goes
    assert _step(run=_run(JobStatus.RUNNING), ratings=_ratings(unclear=1), review=OPEN, undecided=1) == "run"
    assert _step(run=_run(JobStatus.COMPLETED), ratings=_ratings(unclear=1), review=OPEN, undecided=1) == "changes"


def test_ac40_a_theme_that_is_not_approved_waits_on_the_machine() -> None:
    record = SimpleNamespace(sign_off=SimpleNamespace(state="draft"), build=SimpleNamespace(state="idle", error=None))
    for state in ({"boxes": 0, "boxes_open": 0}, {"boxes": 4, "boxes_open": 2}, {"boxes": 4, "boxes_open": 0}):
        assert _next_of_draft({**state, "status": "draft"}, record)[0] == "machine"  # type: ignore[arg-type]
