"""What the voting rules read besides a meeting's facts (spec voting-rules-engine, slice 4): engagement state, published ESG
facts, the nominees and the CEO pay of the sector peers. `vote_store.meeting_context` puts them into the `MeetingContext`."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.postgres_models import (
    StwCommitmentModel,
    StwCompanyModel,
    StwEngagementModel,
    StwTransitionModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingModel,
)
from arp.domains.data_hub.public import PublishStore, facts_as_of
from arp.stewardship import voting

OPEN_ENGAGEMENT = ("open", "stalled")


def _months_between(start: date, end: date) -> int:
    return max(0, (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day))


def engagement(s: Session, company_id: str | None, day: date | None) -> tuple[int | None, int | None]:
    """(`missed_commitments`, `months_without_progress`) of a company on `day`; (0, 0) without an open engagement, None where
    the day is unknown or the engagement has no date."""
    if company_id is None or day is None:
        return None, None
    open_ = select(StwEngagementModel).where(
        StwEngagementModel.company_id == company_id, func.lower(StwEngagementModel.status).in_(OPEN_ENGAGEMENT)
    )
    oldest = s.scalars(open_.order_by(StwEngagementModel.started_at.asc().nulls_last()).limit(1)).first()
    if oldest is None:
        return 0, 0
    ids = select(StwEngagementModel.engagement_id).where(StwEngagementModel.company_id == company_id)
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
    for key, field_ids in mapped.items():
        for field_id in field_ids:
            values = sorted(
                facts_as_of(store, day.isoformat(), issuer_key=str(company_uuid), field_id=field_id), key=lambda f: f.period_end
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


def peer_pay(s: Session, meeting: VoteMeetingModel, sector: str | None) -> dict[str, tuple[float, ...]]:
    """Per fiscal period of this meeting's CEO pay: the CEO pay of the other companies of the sector for that period."""
    pay = VoteGovernanceFactModel
    periods = s.scalars(
        select(pay.fiscal_period).where(pay.meeting_id == meeting.meeting_id, pay.fact_key == "ceo_total_pay", pay.grounded, pay.fiscal_period.is_not(None)).distinct()
    ).all()  # fmt: skip
    if not periods or not sector or meeting.company_id is None:
        return {}
    q = (
        select(pay.fiscal_period, VoteMeetingModel.company_id, pay.value_num)
        .join(VoteMeetingModel, VoteMeetingModel.meeting_id == pay.meeting_id)
        .join(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id)
        .where(
            pay.fact_key == "ceo_total_pay", pay.grounded, pay.value_num.is_not(None), pay.fiscal_period.in_(periods),
            StwCompanyModel.sector == sector, VoteMeetingModel.company_id != meeting.company_id,
        )
        .order_by(pay.created_at, pay.fact_id)
    )  # fmt: skip
    latest = {(period, company): value for period, company, value in s.execute(q)}  # the newest fact of a company and period wins
    result: dict[str, list[float]] = {p: [] for p in periods}
    for (period, _), value in latest.items():
        result[period].append(value)
    return {p: tuple(v) for p, v in result.items()}
