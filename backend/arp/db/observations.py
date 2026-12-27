"""Fact ledger: insert-only field observations with their citations, review items and their observation
links, and the rules that turn decisions and cosigns into item states and current facts (spec §2.5,
§2.7, §3.2). `decide` is the §2.7 rule table; `record` and `apply_decision` are the current-fact
table's only writers."""

from __future__ import annotations

import logging
import math
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, case, delete, func, or_, select, true, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from arp.core.computed_inputs import changed_inputs
from arp.core.review_state import FINAL_STATES, REOPEN, cosign_rule, item_state, live_rows
from arp.core.review_state import ItemState as ItemReview
from arp.db.field_ensure import ensure_extracted_field
from arp.db.models import (
    CompanyFact,
    DecisionKind,
    Document,
    FactStatus,
    Field,
    FieldDefinition,
    FieldKind,
    FieldObservation,
    ItemState,
    ReviewCosign,
    ReviewDecision,
    ReviewItem,
    ReviewItemObservation,
    Route,
    Run,
    RunError,
    RunResult,
    ValueCitation,
    ValueState,
)
from arp.db.observation_types import RULE_NOT_APPLICABLE, CitationIn, ObservationIn  # noqa: F401
from arp.db.section_hits import learn_sections
from arp.normalise.parsing import to_number
from arp.normalise.units import convert, lookup_scale, lookup_unit, split_unit
from arp.schemas.review import input_item_key

logger = logging.getLogger(__name__)

FactAction = Literal["insert", "supersede", "noop", "keep", "conflict"]


def _same(a, b) -> bool:
    from arp.core.review_state import same_value

    if isinstance(a, dict | list) or isinstance(b, dict | list):
        return a == b
    return same_value(a, b)


_ACCEPTED = {FactStatus.AUTO_ACCEPTED, FactStatus.APPROVED, FactStatus.EDITED}


def decide(
    current: CompanyFact | None, value, status: FactStatus, value_state: ValueState, *, by_rule: bool = False,
    ingest: bool = False,
) -> FactAction:
    """Spec §2.7: a miss, or a not-applicable set by the applicability rules (`by_rule`), never removes or adds a
    fact (a not-applicable read from a document is a value like any other); a pending value never displaces one,
    a held value displaces only a pending or held one, an accepted different value or status supersedes it.
    `ingest` (a run's new value, not a review decision): an accepted fact is never overwritten; the same value
    changes nothing and a different one is a `conflict` for a person to decide (data rule 1)."""
    if value_state == ValueState.NOT_FOUND or (by_rule and value_state == ValueState.NOT_APPLICABLE):
        return "noop" if current is None else "keep"
    if current is None:
        return "insert"
    if ingest and current.status in _ACCEPTED and status != FactStatus.HELD:
        return "noop" if _same(current.value, value) else "conflict"
    if _same(current.value, value) and current.status == status:
        return "noop"
    if status == FactStatus.PENDING_REVIEW:
        return "keep"
    if status == FactStatus.HELD and current.status in _ACCEPTED:
        return "keep"  # values from another entity's documents never displace an accepted fact
    return "supersede"


def _status(o: ObservationIn) -> FactStatus:
    if o.held or o.route == Route.HOLD:
        return FactStatus.HELD
    if o.route == Route.REVIEW:
        return FactStatus.PENDING_REVIEW
    return FactStatus.AUTO_ACCEPTED


def _numeric(v) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        return None
    return Decimal(repr(v))


def _current(session: Session, obs: FieldObservation | ObservationIn) -> CompanyFact | None:
    return _current_at(session, obs, obs.period_end)


def _current_at(session: Session, obs: FieldObservation | ObservationIn, period_end: date | None) -> CompanyFact | None:
    """The open fact of the observation's key at `period_end` (a reviewer's corrected period replaces the observation's)."""
    return session.scalar(
        select(CompanyFact)
        .where(
            CompanyFact.company_id == obs.company_id, CompanyFact.field_id == obs.field_id,
            CompanyFact.period_end.is_not_distinct_from(period_end), CompanyFact.basis == obs.basis,
            CompanyFact.valid_to.is_(None),
        )
        .with_for_update()
    )


def _write_fact(
    session: Session, obs: FieldObservation, *, value, status: FactStatus, value_state: ValueState,
    canonical_value, canonical_unit, decision_id: int | None = None, conflicting: bool = False,
    at: datetime | None = None, ingest: bool = False, period_end: date | None = None,
):
    """Applies `decide` to the key's current fact under a row lock. A concurrent first insert for
    the same key trips `uq_company_facts_current`; the savepoint is rolled back and the lookup
    retried once, which then sees the other writer's row. One clock_timestamp() closes the old
    version and opens the new one, so versions never overlap or leave a gap. `at` (the importer's
    replay) dates the change instead, never before the current version opened. `period_end` is a reviewer's
    corrected period, which then keys the fact instead of the observation's."""
    period_end = obs.period_end if period_end is None else period_end
    for attempt in (1, 2):
        try:
            with session.begin_nested():
                current = _current(session, obs) if period_end == obs.period_end else _current_at(session, obs, period_end)
                action = decide(current, value, status, value_state, by_rule=obs.method == RULE_NOT_APPLICABLE, ingest=ingest)
                if action in ("noop", "keep", "conflict"):  # a retry after a lost first-insert race lands here too
                    return action, current
                ts = _at(session, at, current)
                if current is not None:  # closed first: the partial unique index allows one open row
                    current.valid_to = ts
                    session.flush()
                new = CompanyFact(
                    company_id=obs.company_id, field_id=obs.field_id, period_end=period_end, basis=obs.basis,
                    value=value, canonical_value=canonical_value, canonical_unit=canonical_unit, status=status,
                    observation_id=obs.id, decision_id=decision_id, conflicting_sources=conflicting, valid_from=ts,
                )
                session.add(new)
                session.flush()
                if status in _ACCEPTED:
                    learn_sections(session, obs.id, obs.field_id)
                if current is not None:
                    current.superseded_by = new.id
                    session.flush()
            return action, current
        except IntegrityError as exc:
            if attempt == 2 or "uq_company_facts_current" not in str(exc.orig):
                raise


def _ensure_fields(session: Session, observations: list[ObservationIn]) -> None:
    """Registers missing fields as kind=extracted with a minimal definition. ON CONFLICT first, so
    two companies' transactions registering one new field do not collide; ensure_extracted_field
    then refuses a retired or non-extracted field."""
    for field_id, version in sorted({(o.field_id, o.field_version) for o in observations}):
        if session.get(FieldDefinition, (field_id, version)) is None:
            session.execute(insert(Field).values(field_id=field_id, kind=FieldKind.EXTRACTED).on_conflict_do_nothing())
            session.execute(insert(FieldDefinition).values(
                field_id=field_id, version=version, name=field_id, data_type="text", definition={}
            ).on_conflict_do_nothing())
            ensure_extracted_field(session, field_id, session.get(FieldDefinition, (field_id, version)))


_NUMERIC_TYPES = {"number", "currency_amount", "percentage"}


def _fits(data_type: str, value) -> bool:
    """Whether a value matches its field's registered data type; enum, text and dates are unchecked."""
    if value is None:
        return True
    if data_type == "boolean":
        return isinstance(value, bool)
    if data_type in _NUMERIC_TYPES:
        if isinstance(value, bool):
            return False
        if isinstance(value, int | float):
            return True
        try:
            float(str(value).replace(",", ""))
            return True
        except ValueError:
            return False
    return True


def _run_error(session: Session, o: ObservationIn, error: dict) -> None:
    if o.run_id is not None:
        session.add(RunError(run_id=o.run_id, company_id=o.company_id, error=error))


def fits(session: Session, observations: list[ObservationIn]) -> list[bool]:
    """Whether each value fits its field's registered data type (what `record` keeps)."""
    types = {
        (d.field_id, d.version): d.data_type
        for d in session.scalars(select(FieldDefinition).where(
            tuple_(FieldDefinition.field_id, FieldDefinition.version).in_({(o.field_id, o.field_version) for o in observations})
        ))
    } if observations else {}
    return [_fits(types.get((o.field_id, o.field_version), ""), o.value) for o in observations]


def apply_observation(
    session: Session, row: FieldObservation, o: ObservationIn, *, at: datetime | None = None, ingest: bool = False,
):
    """The current-fact update for one stored observation (`row`, recorded from `o`); trial ones make none.
    `at` dates the change (default: now). Returns `_write_fact`'s (action, current fact), or None for a trial."""
    if not o.trial:
        return _write_fact(
            session, row, value=row.value, status=_status(o), value_state=o.value_state,
            canonical_value=row.canonical_value, canonical_unit=o.canonical_unit, conflicting=o.conflicting_sources, at=at,
            ingest=ingest,
        )
    return None


def record(
    session: Session, observations: list[ObservationIn], *, apply_facts: bool = True, conflicts: list | None = None,
    settled: list | None = None,
) -> list[int | None]:
    """Inserts the observations and their citations, then (unless `apply_facts` is False) updates the
    current facts of every non-trial observation. A value that does not fit its field's data type is
    left out (None in the result) and a citation to an unregistered document dropped; each is reported
    to the observation run's run_errors. Returns the observation ids, aligned with `observations`.
    A run's value against an accepted fact (data rule 1): the same value stores nothing (None in the result);
    a different one is stored, leaves the fact and is appended to `conflicts` as (observation, row, fact);
    the same one is appended to `settled`, so its review item is not queued either."""
    from arp.db.run_files import _jsonb_safe

    if not observations:
        return []
    _ensure_fields(session, observations)
    ok = fits(session, observations)
    cited = {c.doc_id for o in observations for c in o.citations}
    known = set(session.scalars(select(Document.doc_id).where(Document.doc_id.in_(cited)))) if cited else set()
    ids: list[int | None] = []
    for o, fit in zip(observations, ok, strict=True):
        if not fit:
            _run_error(session, o, _jsonb_safe({"kind": "invalid_value", "field_id": o.field_id, "raw": o.value}))
            ids.append(None)
            continue
        action, current = None, None
        ingest = apply_facts and not o.trial and o.run_id is not None  # a run's value; loads keep superseding
        if ingest:
            current = _current(session, o)
            action = decide(current, _jsonb_safe(o.value), _status(o), o.value_state,
                            by_rule=o.method == RULE_NOT_APPLICABLE, ingest=True)
            if action == "noop" and current is not None and current.status in _ACCEPTED:
                ids.append(None)  # the accepted value again: nothing to store
                if settled is not None:
                    settled.append(o)
                continue
        row = FieldObservation(
            company_id=o.company_id, field_id=o.field_id, field_version=o.field_version, source_kind=o.source_kind,
            run_id=o.run_id, source_id=o.source_id, load_id=o.load_id, period_start=o.period_start,
            period_end=o.period_end, basis=o.basis, value=_jsonb_safe(o.value), value_state=o.value_state,
            unit=o.unit, canonical_value=_numeric(o.canonical_value), canonical_unit=o.canonical_unit,
            scale_applied=o.scale_applied, fx_rate=o.fx_rate, fx_rate_ref=o.fx_rate_ref, qualifiers=_jsonb_safe(o.qualifiers),
            confidence=o.confidence, checks=_jsonb_safe(o.checks), route=o.route, method=o.method,
        )
        session.add(row)
        session.flush()
        ids.append(row.id)
        for c in o.citations:
            if c.doc_id not in known:
                logger.warning("citation to unregistered document %s dropped (field %s)", c.doc_id, o.field_id)
                _run_error(session, o, {"kind": "unregistered_citation", "doc_id": c.doc_id})
                continue
            session.add(ValueCitation(observation_id=row.id, **{**_jsonb_safe(vars(c)), "role": c.role}))
        if action != "conflict" and apply_facts:
            # another run may have committed this fact since the look above: its accepted value then wins too
            action, current = apply_observation(session, row, o, ingest=ingest) or (None, None)
            if ingest and action == "noop" and current is not None and current.status in _ACCEPTED and settled is not None:
                settled.append(o)
        if action == "conflict" and conflicts is not None:
            conflicts.append((o, row, current))
    session.flush()
    return ids


def rejected_before(session: Session, fact: CompanyFact, value) -> bool:
    """Whether a conflict on `fact` raised by the same `value` was already decided `reject` (keep accepted)."""
    for item in session.scalars(select(ReviewItem).where(
        ReviewItem.payload["kind"].astext == "conflict",
        ReviewItem.payload["accepted"]["fact_id"].astext == str(fact.id),
        ReviewItem.state.in_((ItemState.SECOND_DONE, ItemState.FINAL)),
    )):
        rows = live_rows(list(session.scalars(select(ReviewDecision.row).where(ReviewDecision.review_item_id == item.id).order_by(ReviewDecision.id))))
        if rows and rows[-1].get("decision") == DecisionKind.REJECT and _same(item.payload.get("new_value"), value):
            return True
    return False


_DECIDED = {DecisionKind.APPROVE: FactStatus.APPROVED, DecisionKind.EDIT: FactStatus.EDITED,
            DecisionKind.CORRECT: FactStatus.EDITED, DecisionKind.HOLD: FactStatus.HELD}


_SKIP = object()


def _target_observation(session: Session, run_id: str, company_id, payload: dict, observation_id=None) -> int | None:
    """The run's latest observation of the company for the (field, period, basis) the payload names."""
    from arp.db.to_observations import review_target  # imports this module

    target = review_target(payload)
    if target is None:
        return None
    field_id, period, basis = target
    try:
        period_end = date.fromisoformat(period) if period else None
    except ValueError:
        return None  # an unparseable period made no observation
    return session.scalar(select(FieldObservation.id).where(
        FieldObservation.run_id == run_id, FieldObservation.company_id == company_id,
        FieldObservation.field_id == field_id, FieldObservation.period_end.is_not_distinct_from(period_end),
        FieldObservation.basis == basis,
        FieldObservation.id == observation_id if observation_id is not None else true(),
    ).order_by(FieldObservation.id.desc()).limit(1))


def _proposal_review(session, run_id, item_key, company_id, payload, observation_id):
    """Only allow replacing the same company's proposal, even on a concurrent first insert."""
    from arp.db.to_observations import review_target

    found = _target_observation(session, run_id, company_id, payload, observation_id)
    if found is None:
        raise ValueError("vote_identity_conflict")
    prior = session.execute(
        select(ReviewItem.id, ReviewItem.payload, (ReviewItem.company_id == company_id).label("same_company"))
        .where(ReviewItem.run_id == run_id, ReviewItem.item_key == item_key).with_for_update()
    ).one_or_none()
    if prior is None:
        return found, False  # a concurrent insert must not be overwritten without validation
    prior_proposal = {"proposal": prior.payload.get("proposal")}
    if not prior.same_company or review_target(prior_proposal) != review_target(payload):
        raise ValueError("vote_identity_conflict")
    return found, ReviewItem.id == prior.id


def queue_item(
    session: Session, run_id: str, item_key: str, payload: dict, *, company_id, observation_id: int | None, queued_at,
) -> int:
    """Queues a review item (re-queueing a key replaces its payload) and links it to the observations
    it decides: a value item to its one observation (`observation_id`, else the run's observation of the
    field, period and basis its payload names for the item's company, else the one it had), a whole-record item (no observation, keyed by the
    company id) to every observation of its run and company routed to review. Returns the item id."""
    can_replace = None
    if "proposal" in payload:
        observation_id, can_replace = _proposal_review(session, run_id, item_key, company_id, payload, observation_id)
    stmt = insert(ReviewItem).values(
        run_id=run_id, item_key=item_key, company_id=company_id, observation_id=observation_id, payload=payload,
        queued_at=queued_at,
    )
    item = session.execute(
        stmt.on_conflict_do_update(
            constraint="uq_review_items_key", where=can_replace,
            set_={
                "payload": stmt.excluded.payload,
                "company_id": stmt.excluded.company_id,
                # a re-queue without a link (queue_for_review) keeps the one the item has
                "observation_id": func.coalesce(stmt.excluded.observation_id, ReviewItem.observation_id),
            },
        ).returning(ReviewItem.id, ReviewItem.observation_id, ReviewItem.company_id, ReviewItem.payload)
    ).one_or_none()
    if item is None:
        raise ValueError("vote_identity_conflict")
    observation = item.observation_id
    if observation_id is None and item.company_id is not None:
        # the payload's observation for the item's company now: a re-queued key may have changed company
        found = _target_observation(session, run_id, item.company_id, payload)
        if found is not None and found != observation:
            observation = found
            session.execute(update(ReviewItem).where(ReviewItem.id == item.id).values(observation_id=observation))
    if observation is not None:
        session.execute(delete(ReviewItemObservation).where(
            ReviewItemObservation.review_item_id == item.id, ReviewItemObservation.observation_id != observation,
        ))
        linked = [observation]
    elif item.company_id is not None and item_key == item.payload.get("company_id"):
        linked = session.scalars(select(FieldObservation.id).where(
            FieldObservation.run_id == run_id, FieldObservation.company_id == item.company_id,
            FieldObservation.route == Route.REVIEW,
        )).all()
    else:
        linked = []
    if linked:
        session.execute(insert(ReviewItemObservation).values(
            [{"review_item_id": item.id, "observation_id": o} for o in linked]
        ).on_conflict_do_nothing())
    return item.id


def _edited(obs: FieldObservation, edit, *, whole_record: bool):
    """The value an edit gives this observation, or _SKIP. Vote edits carry `vote`
    (voting/pipeline._human_decision_from_review_row); theme edits (the generic override box,
    `{"value": ...}`) replace the verdict; extraction edits carry `value`. A whole-record edit
    sets only the fields it names by field_id."""
    if not isinstance(edit, dict):
        edit = {"value": edit}
    if whole_record:
        return edit.get(obs.field_id, _SKIP)
    if obs.field_id.startswith("vote:"):
        return edit.get("vote", edit.get("value", obs.value))
    if obs.field_id.startswith("theme:"):
        base = obs.value if isinstance(obs.value, dict) else {}
        verdict = edit.get("verdict", edit.get("value", base.get("verdict")))
        return {**base, "verdict": verdict, "exposure_estimate": edit.get("exposure_estimate", base.get("exposure_estimate"))}
    return edit.get("value", obs.value)


_TYPED_NUMBER = re.compile(r"\s*(-?\d[\d.,]*)\s*(.*?)\s*")


def _scaled(unit: str | None) -> tuple[float, str | None]:
    """(scale, base unit) of a unit text; a scale word alone ("million") has no base unit."""
    if not unit:
        return 1.0, None
    scale, _, base = split_unit(unit)
    if lookup_unit(base) is None and (hit := lookup_scale(unit)):
        return hit[0], None
    return scale, base or None


def _typed(value) -> tuple[float | None, str | None]:
    """The number a reviewer typed and the unit text after it ("1,100 million" -> 1100, "million"); (None, None) when it is
    no number, or its text after the number is no unit ("1100 (restated)", "5-7"), so it stays as typed."""
    if isinstance(value, bool):
        return None, None
    if isinstance(value, int | float):
        return value, None
    if not isinstance(value, str):
        return None, None
    if (whole := to_number(value)) is not None:
        return whole, None
    typed = _TYPED_NUMBER.fullmatch(value)
    number = to_number(typed[1]) if typed else None
    if number is None or not typed[2]:
        return None, None
    scale, base = _scaled(typed[2])
    return (number, typed[2]) if scale != 1.0 or lookup_unit(base) is not None else (None, None)


def _corrected(session: Session, obs: FieldObservation, value, edit: dict) -> tuple[Any, Decimal | None, str | None, date | None]:
    """A reviewer's correction of a numeric value as extraction would have stored it: the number, its canonical value
    and canonical unit, and the corrected period. A correction in the unit the value was extracted in scales like the
    extracted value did (the observation's own canonical value over its value: a scale in the raw text, a header unit,
    an FX rate). One with a unit of its own, or for a value that was not found, is converted into the field's unit. A
    correction that is no number, or whose unit cannot be converted, keeps what was typed and has no canonical value,
    so a rating then reads the value as typed."""
    try:
        period_end = date.fromisoformat(edit["period_end"]) if edit.get("period_end") else None
    except (TypeError, ValueError):  # a legacy row's text; the API now refuses these
        period_end = None
    canonical_value, canonical_unit = _numeric(edit.get("canonical_value")), edit.get("canonical_unit")
    number, typed_unit = _typed(value)
    if canonical_value is not None or number is None:
        return value, canonical_value, canonical_unit, period_end
    unit = typed_unit or (edit.get("unit") if edit.get("unit") != obs.unit else None)
    own = obs.value if isinstance(obs.value, int | float) and not isinstance(obs.value, bool) else None
    if unit is None and own and obs.canonical_value is not None:
        return number, Decimal(repr(number)) * Decimal(obs.canonical_value) / Decimal(repr(own)), obs.canonical_unit, period_end
    target = obs.canonical_unit or session.scalar(select(FieldDefinition.unit).where(
        FieldDefinition.field_id == obs.field_id, FieldDefinition.version == obs.field_version))
    scale, base = _scaled(unit or obs.unit)
    base = base or _scaled(obs.unit)[1]  # a scale word alone keeps the observation's unit
    amount = number * scale
    if not target:
        known = lookup_unit(base) if base else None
        return number, _numeric(amount), (known.canonical if known and known.factor == 1 else base or None), period_end
    converted = amount if not base else convert(amount, base, target).value  # no unit anywhere: taken as already in the field's unit
    return number, _numeric(converted), target if converted is not None else None, period_end


def _at(session: Session, at: datetime | None, current: CompanyFact | None) -> datetime:
    """When a fact change happens: `at`, but not before the current version opened; None is now."""
    if at is None:
        return session.scalar(select(func.clock_timestamp()))
    return max(at, current.valid_from) if current is not None else at


def _review_rank(status):
    """2 for a value a person reviewed, 1 for an auto-accepted one, 0 for one still open or held."""
    return case((status.in_([FactStatus.APPROVED, FactStatus.EDITED]), 2), (status == FactStatus.AUTO_ACCEPTED, 1), else_=0)


def close_facts(session: Session, fact_ids: list[int]) -> None:
    """Ends current facts that another source's figure replaces; their history stays."""
    session.execute(update(CompanyFact).where(CompanyFact.id.in_(fact_ids), CompanyFact.valid_to.is_(None))
                    .values(valid_to=func.clock_timestamp()))


def close_for_merge(session: Session, keep: UUID, drop: UUID) -> int:
    """Before `drop`'s facts move to `keep`: for each (field, period, basis) both have current, closes the one with the
    lower review rank (`keep`'s on a tie), so the better-reviewed fact stays and `uq_company_facts_current` holds.
    Returns how many facts it closed."""
    other = aliased(CompanyFact)
    closed = 0
    for loser, winner in ((keep, drop), (drop, keep)):  # the first pass closes `keep`'s only when `drop`'s ranks higher
        stronger = (_review_rank(other.status) > _review_rank(CompanyFact.status)) if loser == keep else true()
        closed += session.execute(
            update(CompanyFact)
            .where(
                CompanyFact.company_id == loser, CompanyFact.valid_to.is_(None),
                select(other.id).where(
                    other.company_id == winner, other.field_id == CompanyFact.field_id, other.basis == CompanyFact.basis,
                    other.period_end.is_not_distinct_from(CompanyFact.period_end), other.valid_to.is_(None), stronger,
                ).exists(),
            )
            .values(valid_to=func.clock_timestamp())
        ).rowcount
    return closed


def _close_other_periods(session: Session, obs: FieldObservation, period_end: date | None, at: datetime | None = None) -> None:
    """A decision writing `obs`'s fact at `period_end` retires every open fact of this observation at another period
    (a corrected period leaves the fact at the replaced one behind, whatever its status)."""
    for old in session.scalars(select(CompanyFact).where(
        CompanyFact.observation_id == obs.id, CompanyFact.valid_to.is_(None), CompanyFact.period_end.is_distinct_from(period_end),
    ).with_for_update()):
        old.valid_to = _at(session, at, old)
    session.flush()


def _reject(session: Session, obs: FieldObservation, at: datetime | None = None) -> None:
    """A rejected value that is the key's current pending fact stops being current; no other
    version takes its place."""
    with session.begin_nested():
        current = _current(session, obs)
        if current is not None and current.observation_id == obs.id and current.status == FactStatus.PENDING_REVIEW:
            current.valid_to = _at(session, at, current)
            session.flush()


def _computed_from(session: Session, item: ReviewItem, effective: dict) -> list[FieldObservation]:
    """The observations of the run's computed rows made from this item's value, unit or period, where `effective` changes it."""
    field = (item.payload or {}).get("field") or {}
    field_id = field.get("field_id") or item.payload.get("field_id")
    if item.company_id is None or not field_id:
        return []
    out: list[FieldObservation] = []
    results = session.scalars(select(RunResult.result).where(
        RunResult.run_id == item.run_id, RunResult.company_id == item.company_id,
        RunResult.result.contains({"fields": [{"computed_used": [{"field_id": field_id}]}]}),
    ))
    for result in results:
        for f in result.get("fields", []):
            used = [u for u in f.get("computed_used") or [] if u["field_id"] == field_id and u.get("period_end") == field.get("period_end")]
            if not used or not changed_inputs(lambda _field, _period: item.item_key, used, {item.item_key: effective}):
                continue
            period_end = date.fromisoformat(f["period_end"]) if f.get("period_end") else None
            out += session.scalars(select(FieldObservation).where(
                FieldObservation.run_id == item.run_id, FieldObservation.company_id == item.company_id,
                FieldObservation.field_id == f["field_id"], FieldObservation.period_end.is_not_distinct_from(period_end),
            ))
    return out


def _retire_computed(session: Session, item: ReviewItem, effective: dict) -> None:
    """A final reject or edit of a value, unit or period that a computed row of the run was made from: the computed row's
    fact stops being current (no other version takes its place), as a rejected pending fact does."""
    for obs in _computed_from(session, item, effective):
        with session.begin_nested():
            current = _current(session, obs)
            if current is not None and current.observation_id == obs.id:
                current.valid_to = _at(session, None, current)
                session.flush()


_CLOCK_SLACK = timedelta(seconds=1)  # `decided_at` is the server's clock, `valid_to` the database's


def _fold(session: Session, item: ReviewItem, rows: list[dict], cosigns_upto: int | None = None) -> ItemReview:
    """The review state of an item with these decision rows."""
    signed = set(session.scalars(
        select(ReviewCosign.row["decision_decided_at"].astext).where(
            ReviewCosign.review_item_id == item.id, ReviewCosign.id <= cosigns_upto if cosigns_upto is not None else true(),
        )
    ))
    run_type = session.scalar(select(Run.run_type).where(Run.run_id == item.run_id))
    return item_state(rows, cosigned_at=signed, cosign_required=cosign_rule(run_type))


def _final_decision(session: Session, item: ReviewItem) -> dict | None:
    rows = session.scalars(select(ReviewDecision.row).where(ReviewDecision.review_item_id == item.id).order_by(ReviewDecision.id)).all()
    state = _fold(session, item, rows)
    return state.effective if state.state in FINAL_STATES else None


def _taken_back(session: Session, decision_id: int | None) -> bool:
    """Whether a person took this decision back."""
    item_id = session.scalar(select(ReviewDecision.review_item_id).where(ReviewDecision.id == decision_id))
    if item_id is None:
        return False
    rows = session.execute(select(ReviewDecision.id, ReviewDecision.row).where(ReviewDecision.review_item_id == item_id).order_by(ReviewDecision.id)).all()
    decision = next(r for i, r in rows if i == decision_id)
    return all(r is not decision for r in live_rows([r for _, r in rows]))


def _same_key(fact: CompanyFact) -> tuple[ColumnElement[bool], ...]:
    return (CompanyFact.company_id == fact.company_id, CompanyFact.field_id == fact.field_id, CompanyFact.basis == fact.basis,
            CompanyFact.period_end.is_not_distinct_from(fact.period_end))


def _standing(session: Session, fact: CompanyFact) -> CompanyFact | None:
    """`fact`, or where the decision behind it was taken back, the version that decision replaced; None when there is none."""
    seen: set[int | None] = set()
    found: CompanyFact | None = fact
    while found is not None and _taken_back(session, found.decision_id):
        if found.decision_id in seen:
            return None
        seen.add(found.decision_id)
        found = session.scalar(select(CompanyFact).where(
            CompanyFact.superseded_by.in_(select(CompanyFact.id).where(CompanyFact.decision_id == found.decision_id)), *_same_key(fact),
        ).order_by(CompanyFact.id.desc()).limit(1))
    return found


def _input_changed(session: Session, obs: FieldObservation) -> bool:
    """Whether `obs` was computed from a value that is rejected or changed for good."""
    for result in session.scalars(select(RunResult.result).where(RunResult.run_id == obs.run_id, RunResult.company_id == obs.company_id)):
        key = input_item_key(result.get("issuer_key") or "")
        for f in result.get("fields", []):
            used = f.get("computed_used") or []
            if not used or f["field_id"] != obs.field_id or f.get("period_end") != (obs.period_end and obs.period_end.isoformat()):
                continue
            keys = [key(u["field_id"], u.get("period_end")) for u in used]
            items = session.scalars(select(ReviewItem).where(ReviewItem.run_id == obs.run_id, ReviewItem.item_key.in_(keys)))
            if changed_inputs(key, used, {i.item_key: d for i in items if (d := _final_decision(session, i))}):
                return True
    return False


def _rejected(session: Session, obs: FieldObservation) -> bool:
    items = session.scalars(select(ReviewItem).join(ReviewItemObservation, ReviewItemObservation.review_item_id == ReviewItem.id)
                            .where(ReviewItemObservation.observation_id == obs.id))  # fmt: skip
    return any((d := _final_decision(session, i)) and d["decision"] == "reject" for i in items)


def _undo_decision(session: Session, item: ReviewItem, decision_id: int, effective: dict, decided_at: str, at: datetime | None) -> None:
    """Puts the facts back to where they were before a final decision (`effective`, stored as `decision_id`; `decided_at` is when it
    became final): the versions it wrote are closed, and those it replaced or closed are current again, as new versions. Where the
    decision behind such a version was taken back itself, the one before it comes back (`_standing`). A computed value stays closed while
    another of its inputs is rejected or changed, and a key whose fact came from elsewhere since keeps it."""
    written = session.scalars(select(CompanyFact).where(CompanyFact.decision_id == decision_id).with_for_update()).all()  # an undo before this one wrote it again
    own = select(ReviewItemObservation.observation_id).where(ReviewItemObservation.review_item_id == item.id)
    computed = [o.id for o in _computed_from(session, item, effective) if not _rejected(session, o)]
    since = datetime.fromisoformat(decided_at) - _CLOCK_SLACK
    closed = session.scalars(select(CompanyFact).where(CompanyFact.valid_to.is_not(None), or_(
        CompanyFact.superseded_by.in_([f.id for f in written]),
        CompanyFact.superseded_by.is_(None) & CompanyFact.observation_id.in_(own) & (CompanyFact.valid_to >= since),
        CompanyFact.superseded_by.is_(None) & CompanyFact.observation_id.in_(computed),
    )).order_by(CompanyFact.valid_to.desc(), CompanyFact.id.desc())).all()
    for fact in written:
        if fact.valid_to is None:
            fact.valid_to = _at(session, at, fact)
    session.flush()
    for version in closed:  # newest first: an older version of a key that is current again stays closed
        if session.scalar(select(CompanyFact.id).where(CompanyFact.valid_to.is_(None), *_same_key(version))) is not None:
            continue
        fact = _standing(session, version)
        if fact is not None and not _input_changed(session, session.get(FieldObservation, fact.observation_id)):
            session.add(CompanyFact(
                company_id=fact.company_id, field_id=fact.field_id, period_end=fact.period_end, basis=fact.basis, value=fact.value,
                canonical_value=fact.canonical_value, canonical_unit=fact.canonical_unit, status=fact.status, observation_id=fact.observation_id,
                decision_id=fact.decision_id, conflicting_sources=fact.conflicting_sources, valid_from=_at(session, at, fact),
            ))
            session.flush()


def applies_facts(run_params: dict | None) -> bool:
    """Whether a run's values become facts: not for a trial run, nor for one whose `outputs` leave out `database`."""
    params = run_params or {}
    return not params.get("trial") and "database" in params.get("outputs", ["database"])


def apply_decision(
    session: Session, review_item_id: int, decision: DecisionKind, edited_value: Any | None, decision_id: int,
    *, at: datetime | None = None,
) -> None:
    """A final review decision on the observations its item is linked to (`queue_item`): the item's
    observation, or for a whole-record item every observation of its run and company routed to review.
    approve/edit/correct/hold set the fact; reject retires a pending fact the rejected
    observation made current; escalate changes nothing. Runs that make no facts (`applies_facts`) never do. `at` dates the
    change (default: now)."""
    item = session.get(ReviewItem, review_item_id)
    if item is None or decision == DecisionKind.ESCALATE:
        return
    run = session.get(Run, item.run_id)
    if run is not None and not applies_facts(run.params):
        return
    whole_record = item.observation_id is None
    observations = session.scalars(
        select(FieldObservation).join(ReviewItemObservation, ReviewItemObservation.observation_id == FieldObservation.id)
        .where(ReviewItemObservation.review_item_id == item.id).order_by(FieldObservation.id)
    ).all()
    status = _DECIDED.get(decision)
    for obs in observations:
        if decision == DecisionKind.REJECT:
            _reject(session, obs, at)
            continue
        value, state = obs.value, obs.value_state
        canonical_value, canonical_unit, period_end = obs.canonical_value, obs.canonical_unit, None
        if status == FactStatus.EDITED and edited_value is not None:
            value = _edited(obs, edited_value, whole_record=whole_record)
            if value is _SKIP:
                continue
            edit = edited_value if isinstance(edited_value, dict) else {}
            state = ValueState.NOT_FOUND if value is None else ValueState.FOUND
            value, canonical_value, canonical_unit, period_end = _corrected(session, obs, value, edit)
        _close_other_periods(session, obs, obs.period_end if period_end is None else period_end, at)
        _write_fact(
            session, obs, value=value, status=status, value_state=state, canonical_value=canonical_value,
            canonical_unit=canonical_unit, decision_id=decision_id, at=at, period_end=period_end,
        )


def repair_edited_facts(session: Session, *, apply: bool) -> tuple[int, int]:
    """Gives the current edited facts that a correction left as text without a canonical value the number and
    canonical value `_corrected` now makes (S1-01), as a new version of the fact (the stored text stays in the closed
    one). A correction whose canonical value cannot be made, or whose period is not the fact's, is left and counted.
    Returns (facts changed, facts left); nothing is written unless `apply`."""
    rows = session.execute(
        select(CompanyFact, FieldObservation, ReviewDecision.edited_value)
        .join(FieldObservation, FieldObservation.id == CompanyFact.observation_id)
        .join(ReviewDecision, ReviewDecision.id == CompanyFact.decision_id)
        .where(CompanyFact.status == FactStatus.EDITED, CompanyFact.valid_to.is_(None), CompanyFact.canonical_value.is_(None))
    ).all()
    changed = left = 0
    for fact, obs, edited in rows:
        edit = edited if isinstance(edited, dict) else {}
        value, canonical_value, canonical_unit, period_end = _corrected(session, obs, fact.value, edit)
        if canonical_value is None or period_end not in (None, fact.period_end):
            left += 1
            continue
        changed += 1
        if apply:
            ts = _at(session, None, fact)
            fact.valid_to = ts
            session.flush()  # closed first: the partial unique index allows one open row
            new = CompanyFact(
                company_id=fact.company_id, field_id=fact.field_id, period_end=fact.period_end, basis=fact.basis, value=value,
                canonical_value=canonical_value, canonical_unit=canonical_unit, status=fact.status, observation_id=fact.observation_id,
                decision_id=fact.decision_id, conflicting_sources=fact.conflicting_sources, valid_from=ts,
            )
            session.add(new)
            session.flush()
            fact.superseded_by = new.id
    return changed, left


def queue_unqueued(session: Session, run_id: str, row: dict, *, queued_at) -> None:
    """A decision or cosign `row` on an item never queued (an auto-accepted value, a whole record):
    queues it now, linked as `queue_item` links queued ones, so the decision has an item and reaches
    the facts. `queued_at` is the row's own time (its `decided_at` / `cosigned_at`)."""
    from arp.db.to_observations import unqueued_item  # imports this module

    item_key = row.get("item_key")
    if not item_key or session.scalar(select(ReviewItem.id).where(ReviewItem.run_id == run_id, ReviewItem.item_key == item_key)):
        return
    stored = session.execute(select(RunResult.company_id, RunResult.result).where(RunResult.run_id == run_id).order_by(RunResult.id)).all()
    found = unqueued_item((r for _, r in stored), item_key)
    if found is None:
        return
    result, payload = found
    entity = next(c for c, r in stored if r is result)
    payload = {**payload, "queued_at": row.get("decided_at") or row.get("cosigned_at")}
    queue_item(session, run_id, item_key, payload, company_id=entity, observation_id=None, queued_at=queued_at)


def apply_review(
    session: Session, run_id: str, item_key: str | None, *, decisions_upto: int | None = None, cosigns_upto: int | None = None,
    at: datetime | None = None,
) -> None:
    """Once the item's decision is final (its cosign or second review done, where the run type
    needs one), the facts behind it take it (`apply_decision` decides which).
    Until then they stay as they are. `*_upto` (row ids) replay the item as it stood then, `at`
    dates the fact change (default: now)."""
    item = session.scalar(select(ReviewItem).where(ReviewItem.run_id == run_id, ReviewItem.item_key == item_key))
    if item is None:
        return
    rows = session.execute(
        select(ReviewDecision.id, ReviewDecision.row).where(
            ReviewDecision.review_item_id == item.id,
            ReviewDecision.id <= decisions_upto if decisions_upto is not None else true(),
        ).order_by(ReviewDecision.id)
    ).all()
    state = _fold(session, item, [r for _, r in rows], cosigns_upto)
    item.state = ItemState(state.state)
    if rows and rows[-1][1].get("step") == REOPEN:
        undone = _fold(session, item, [r for _, r in rows[:-1]], cosigns_upto)
        if undone.state in FINAL_STATES and undone.effective is not state.effective:
            _undo_decision(session, item, next(i for i, r in rows if r is undone.effective), undone.effective, undone.rows[-1]["decided_at"], at)
        return  # the facts are those of the state before, also where that is final
    if state.state not in FINAL_STATES:
        return
    eff = state.effective
    decision_id = next(i for i, r in rows if r is eff)
    edited = eff.get("corrected_value") or eff.get("edited_value")
    apply_decision(session, item.id, DecisionKind(eff["decision"]), edited, decision_id, at=at)
    if eff["decision"] in ("reject", "edit", "correct"):
        _retire_computed(session, item, eff)
