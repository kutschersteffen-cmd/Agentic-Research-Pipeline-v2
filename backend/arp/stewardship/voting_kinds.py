"""Kinds of ballot items and which positions of the guidelines cover them (spec voting-rules-engine, slice 1).

`classify` refines `arp.stewardship.voting.classify`, which stays as it is for guideline versions without rules.
Pure functions on text; nothing is read or written here."""

from __future__ import annotations

from arp.stewardship import voting

# First match wins, case-insensitive on the item text; only items that `voting.classify` leaves as `other`.
_TEXT_KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("share_issuance", ("pre-emptive", "preemptive")),
    ("equity_plan", ("equity plan", "incentive plan", "stock plan", "share plan", "stock purchase plan")),
    ("share_buyback", ("repurchase", "buyback", "buy back", "buy-back", "market purchase")),
    ("related_party_transaction", ("related party", "related-party")),
    ("takeover_defence", ("rights plan", "poison pill", "anti-takeover", "takeover")),
    ("merger_acquisition", ("merger", "acquisition", "business combination")),
    ("non_executive_fees", ("remuneration of directors", "compensation of directors", "directors' fees")),
    ("remuneration_policy", ("remuneration policy", "remuneration report", "remuneration system", "compensation policy", "compensation report")),
    ("say_on_climate", ("climate plan", "climate report", "climate strategy", "climate transition", "say on climate")),
    ("financial_statements", ("financial statements", "annual accounts", "annual report")),
    ("discharge", ("discharge",)),
    ("dividend_allocation", ("dividend", "allocation of income", "allocation of profit", "allocation of earnings", "appropriation of")),
    ("capital_structure", ("dual-class", "dual class", "recapitalization", "one vote per share", "multiple voting")),
    ("articles_amendment", ("articles of", "bylaw", "by-law", "certificate of incorporation")),
)  # fmt: skip
_NON_EXEC_WHO = ("non-executive", "outside director", "supervisory board")
_NON_EXEC_WHAT = ("fee", "remuneration", "compensation")

KINDS = (
    "director_election", "say_on_pay", "say_on_pay_frequency", "auditor_ratification",
    "shareholder_proposal_environmental", "shareholder_proposal_social", "shareholder_proposal_governance", "other",
    *(k for k, _ in _TEXT_KINDS),
)  # fmt: skip


def _text_kind(low: str) -> str:
    """The first kind of the table whose words occur in the text, else `other`."""
    for kind, words in _TEXT_KINDS:
        if any(w in low for w in words):
            return kind
        if kind == "non_executive_fees" and any(w in low for w in _NON_EXEC_WHO) and any(w in low for w in _NON_EXEC_WHAT):
            return kind
    return "other"


def classify(description: str | None, categories: list[str], proponent: str | None) -> tuple[str, str | None]:
    """(kind, director name) of a vote item."""
    kind, director = voting.classify(description, categories, proponent)
    low = (description or "").lower()
    if kind == "say_on_pay" and "frequency" in low:
        return "say_on_pay_frequency", None
    return (_text_kind(low) if kind == "other" else kind), director


_DIRECTOR_ROLE = {  # vote_target -> the role a director election needs for the position to cover it (None: every director)
    "nomination_committee_chair": "nomination_committee_chair", "board_chair": "board_chair",
    "combined_chair_ceo": "board_chair", "responsible_director": "board_chair",
    "committee_chair_responsible": "compensation_committee_chair", "non_independent_committee_members": "audit_committee_member",
    "overboarded_director": None, "low_attendance_director": None, "non_independent_nominees": None,
}  # fmt: skip
_PAY_KINDS = ("say_on_pay", "remuneration_policy")


def covers(vote_target: str, kind: str, roles: set[str] | None) -> bool:
    """Whether a position with this `vote_target` covers an item of `kind`. The roles of a director are None while
    unknown: a role-bound position then covers, so that nothing is hidden behind a missing fact."""
    if vote_target in _DIRECTOR_ROLE:
        role = _DIRECTOR_ROLE[vote_target]
        return kind == "director_election" and (role is None or roles is None or role in roles)
    if vote_target in _PAY_KINDS:
        return kind in _PAY_KINDS
    return vote_target == kind
