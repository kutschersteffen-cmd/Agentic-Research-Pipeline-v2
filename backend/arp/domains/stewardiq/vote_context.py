"""What the voting rules read besides a meeting's facts (spec voting-rules-engine, slice 4): engagement state, published ESG
facts, the nominees and the CEO pay of the sector peers. `vote_store.meeting_context` puts them into the `MeetingContext`."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.models import AppDocument, Company
from arp.db.postgres_models import (
    StwCommitmentModel,
    StwCompanyModel,
    StwEngagementModel,
    StwTransitionModel,
    VoteDecisionModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingModel,
)
from arp.domains.data_hub.public import PublishStore, copies_of, facts_as_of
from arp.domains.stewardiq.vds_load import SOURCE as VDS_SOURCE
from arp.domains.stewardiq.vote_figures import FIGURES
from arp.domains.stewardiq.vote_figures import pay_tsr_gap_pts as figures_gap
from arp.domains.stewardiq.vote_labels import label
from arp.stewardship import voting, voting_gaps

OPEN_ENGAGEMENT = ("open", "stalled")
COMMITTEES, UNPLACED = "vote_committees", "vote_unplaced"  # namespaces of `app_documents`, key = meeting id


def committees(s: Session, meeting_id: str) -> list[dict]:
    """The committees an analyst entered for the meeting, each with the quote of the proxy statement."""
    doc = s.get(AppDocument, (COMMITTEES, meeting_id))
    return list(doc.payload["committees"]) if doc else []


def pay_tsr_gap_pts(s: Session, meeting_id: str) -> float | None:
    """Pay growth minus shareholder return of the newest year the proxy statement's tags give, in points; None without figures."""
    doc = s.get(AppDocument, (FIGURES, meeting_id))
    return figures_gap(doc.payload if doc else None)


def unplaced(s: Session, meeting_id: str) -> list[dict]:
    """The findings of the last evaluation that stand on no item."""
    doc = s.get(AppDocument, (UNPLACED, meeting_id))
    return list(doc.payload["findings"]) if doc else []


def _months_between(start: date, end: date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day))


def own(model, company_id: str | None, company_uuid: object | None):
    """The rows of a company that has `company_id` (the stewardship id) or `company_uuid` (the registry id); the demo meetings have only the second."""
    ways = [c for c in (model.company_id == company_id if company_id else None, model.company_uuid == company_uuid if company_uuid else None) if c is not None]
    return or_(*ways)


def engagement(s: Session, company_id: str | None, company_uuid: object | None, day: date | None) -> tuple[int | None, int | None]:
    """(`missed_commitments`, `months_without_progress`) of a company on `day`; (0, 0) without an open engagement, None where
    the company or the day is unknown or the engagement has no date."""
    if (company_id is None and company_uuid is None) or day is None:
        return None, None
    mine = own(StwEngagementModel, company_id, company_uuid)
    open_ = select(StwEngagementModel).where(mine, func.lower(StwEngagementModel.status).in_(OPEN_ENGAGEMENT))
    oldest = s.scalars(open_.order_by(StwEngagementModel.started_at.asc().nulls_last()).limit(1)).first()
    if oldest is None:
        return 0, 0
    ids = select(StwEngagementModel.engagement_id).where(mine)
    missed = s.scalar(
        select(func.count()).where(
            StwCommitmentModel.engagement_id.in_(ids), func.lower(StwCommitmentModel.status) == "open",
            StwCommitmentModel.target_date.is_not(None), StwCommitmentModel.target_date < day.isoformat(),
        )
    )  # fmt: skip
    last = s.scalar(
        select(func.max(StwTransitionModel.changed_at)).where(
            StwTransitionModel.engagement_id == oldest.engagement_id, StwTransitionModel.kind == "milestone"
        )
    )  # fmt: skip
    since = last or oldest.started_at
    return int(missed or 0), None if since is None else _months_between(since.date(), day)


def esg(company_uuid: object | None, day: date | None) -> dict[str, bool]:
    """The published ESG facts of the registry company as of `day`, by the catalogue's `published_field_ids`; keys with no
    published value are left out."""
    mapped = {k: e["published_field_ids"] for k, e in voting.CATALOGUE.items() if e.get("published_field_ids")}
    dsn = get_settings().postgres_dsn
    if not mapped or company_uuid is None or day is None or not dsn:
        return {}
    store, found = PublishStore(dsn), {}
    copies = copies_of([i for ids in mapped.values() for i in ids])  # a project's schema copy publishes under its own ids
    for key, field_ids in mapped.items():
        for field_id in field_ids:
            ids = [field_id, *(copy for copy, origin in copies.items() if origin == field_id)]
            values = sorted(
                (f for i in ids for f in facts_as_of(store, day.isoformat(), issuer_key=str(company_uuid), field_id=i)),
                key=lambda f: (f.period_end, f.valid_from),
            )
            if values and isinstance(values[-1].value, bool):
                found[key] = values[-1].value
                break
    return found


def nominees(s: Session, meeting_id: str) -> tuple[str, ...]:
    """The directors up for election at the meeting, in the order of their items."""
    names = []
    for item in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id).order_by(VoteItemModel.item_id)):
        kind, name = voting.classify(item.description, item.categories or [], item.proponent)
        if kind == "director_election" and name:
            names.append(name)
    return tuple(names)


def repeat_years_against(s: Session, meeting: VoteMeetingModel) -> int | None:
    """The consecutive years, ending with the newest year of an own meeting of the company before this one, in which at least one item
    of the same guideline area (`vote_labels`) was voted against management; the highest over all areas. None without an earlier own meeting."""
    if meeting.meeting_date is None or (meeting.company_id is None and meeting.company_uuid is None):
        return None
    mine = select(VoteMeetingModel.meeting_id, VoteMeetingModel.meeting_date).where(
        own(VoteMeetingModel, meeting.company_id, meeting.company_uuid), VoteMeetingModel.source == VDS_SOURCE,
        VoteMeetingModel.meeting_date.is_not(None), VoteMeetingModel.meeting_date < meeting.meeting_date,
    )  # fmt: skip
    years = {meeting_id: day.year for meeting_id, day in s.execute(mine)}
    if not years:
        return None
    against = select(VoteItemModel.meeting_id, VoteItemModel.description, VoteItemModel.categories, VoteItemModel.proponent, VoteDecisionModel.rationale).join(
        VoteDecisionModel, VoteDecisionModel.item_id == VoteItemModel.item_id
    ).where(VoteItemModel.meeting_id.in_(years), VoteDecisionModel.against_management.is_(True))  # fmt: skip
    by_area: dict[str, set[int]] = {}
    for meeting_id, text, categories, proponent, reason in s.execute(against):
        labels = label(text, categories or [], proponent, against=True, reason=reason, source=VDS_SOURCE)
        by_area.setdefault(labels.area or "", set()).add(years[meeting_id])
    newest, best = max(years.values()), 0
    for area_years in by_area.values():
        run = 0
        while newest - run in area_years:
            run += 1
        best = max(best, run)
    return best


def peer_pay(s: Session, meeting: VoteMeetingModel, sector: str | None) -> dict[str, tuple[float, ...]]:
    """Per fiscal period of this meeting's CEO pay: the CEO pay of the other companies of the sector for that period, from meetings
    on or before this one (a backtest must not see later filings). The sector comes from the registry, else from the stewardship company."""
    pay = VoteGovernanceFactModel
    periods = s.scalars(
        select(pay.fiscal_period).where(pay.meeting_id == meeting.meeting_id, pay.fact_key == "ceo_total_pay", pay.grounded, pay.fiscal_period.is_not(None)).distinct()
    ).all()  # fmt: skip
    if not periods or not sector or meeting.meeting_date is None or (meeting.company_id is None and meeting.company_uuid is None):
        return {}
    q = (
        select(pay.fiscal_period, VoteMeetingModel.company_id, VoteMeetingModel.company_uuid, pay.value_num)
        .join(VoteMeetingModel, VoteMeetingModel.meeting_id == pay.meeting_id)
        .outerjoin(Company, Company.id == VoteMeetingModel.company_uuid)
        .outerjoin(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id)
        .where(
            pay.fact_key == "ceo_total_pay", pay.grounded, pay.value_num.is_not(None), pay.fiscal_period.in_(periods),
            func.coalesce(Company.sector, StwCompanyModel.sector) == sector, VoteMeetingModel.meeting_date <= meeting.meeting_date,
            VoteMeetingModel.meeting_id != meeting.meeting_id,
        )
        .order_by(pay.created_at, pay.fact_id)
    )  # fmt: skip
    latest = {}  # the newest fact of a company and period wins
    for period, company_id, company_uuid, value in s.execute(q):
        if (meeting.company_uuid and company_uuid == meeting.company_uuid) or (meeting.company_id and company_id == meeting.company_id):
            continue
        latest[(period, str(company_uuid) if company_uuid else company_id)] = value
    result: dict[str, list[float]] = {p: [] for p in periods}
    for (period, _), value in latest.items():
        result[period].append(value)
    return {p: tuple(v) for p, v in result.items()}


def not_found(s: Session, meeting_id: str) -> frozenset[tuple[str, str | None]]:
    """What a search for missing facts of the meeting read every source for and did not find."""
    row = s.get(AppDocument, (voting_gaps.NAMESPACE, meeting_id))
    return voting_gaps.not_found_in(row.payload if row else None)


def searched(s: Session, meeting_id: str) -> dict[str, list[str]]:
    """The titles of the documents the searches for missing facts of the meeting read, per fact key."""
    row = s.get(AppDocument, (voting_gaps.NAMESPACE, meeting_id))
    found: dict[str, list[str]] = {}
    for r in ((row.payload if row else {}).get("results") or {}).values():
        found[r["fact_key"]] = list(dict.fromkeys([*found.get(r["fact_key"], []), *r.get("documents", [])]))
    return found
