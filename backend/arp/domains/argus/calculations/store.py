"""The tables of the calculations: read them and change them. Every change of a calculation raises `rev` in one transaction."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Text, cast, exists, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from arp.core.auth import Principal, is_author, needs_second_person
from arp.db.calculation_models import CalculationCase, CalculationModel, CalculationResult, CalculationVersion
from arp.db.session import transaction
from arp.domains.argus.projects.store import Conflict, NotFound

KIND = "project_calculations"
STALE = "Someone else changed this calculation. Load it again."
NO_DRAFT = "There is no draft to release."
NO_SUGGESTION = "There is no suggestion."
SECOND_PERSON = "Someone else has to decide this case."
AUTHOR_ONLY = "Only the author takes a case back."
# decision -> the states a case must be in, and the state it gets
DECISIONS = {"approve": ("proposed", "approved"), "reject": ("proposed", "rejected"), "withdraw": ("proposed", "withdrawn"),
             "end": ("approved", "ended"), "take": ("suggested", "proposed"), "discard": ("suggested", "rejected")}


@dataclass(frozen=True)
class Row:
    calculation_id: str
    project_id: str
    field_id: str
    addon_id: str | None
    name: str
    rev: int
    draft: dict | None
    suggestion: dict | None
    released_version: int | None


@dataclass(frozen=True)
class StoredResult:
    calculation_id: str
    company_id: str
    year: int
    version: int
    case_id: str | None
    state: str
    result: dict
    watched: list


@dataclass(frozen=True)
class CaseRow:
    case_id: str
    calculation_id: str
    company_id: str
    year: int
    state: str
    author: str
    author_id: str | None
    reason: str
    body: dict
    note: str | None
    decided_by: str | None


def _row(m: CalculationModel) -> Row:
    return Row(m.calculation_id, m.project_id, m.field_id, m.addon_id, m.name, m.rev, m.draft, m.suggestion, m.released_version)


def _live(session, project_id: str, calculation_id: str, *, lock: bool = False) -> CalculationModel:
    query = select(CalculationModel).where(
        CalculationModel.project_id == project_id, CalculationModel.calculation_id == calculation_id, CalculationModel.removed_at.is_(None))
    found = session.scalar(query.with_for_update() if lock else query)
    if found is None:
        raise NotFound(f"Calculation {calculation_id} not found.")
    return found


def has_released(project_id: str) -> bool:
    """Whether the project has a calculation a person released and did not remove."""
    with transaction() as session:
        return session.scalar(select(CalculationModel.calculation_id).where(
            CalculationModel.project_id == project_id, CalculationModel.released_version.is_not(None), CalculationModel.removed_at.is_(None)).limit(1)) is not None


def list_rows(project_id: str) -> list[Row]:
    with transaction() as session:
        rows = session.scalars(select(CalculationModel).where(
            CalculationModel.project_id == project_id, CalculationModel.removed_at.is_(None)).order_by(CalculationModel.created_at, CalculationModel.calculation_id))
        return [_row(m) for m in rows]


def get_row(project_id: str, calculation_id: str) -> Row:
    with transaction() as session:
        return _row(_live(session, project_id, calculation_id))


def create(project_id: str, field_id: str, addon_id: str | None, name: str, by: str) -> Row:
    """409 when the field has a calculation."""
    with transaction() as session:
        taken = session.scalar(select(CalculationModel.calculation_id).where(
            CalculationModel.project_id == project_id, CalculationModel.field_id == field_id, CalculationModel.removed_at.is_(None)))
        if taken:
            raise Conflict(f"{name} already has a calculation.")
        row = CalculationModel(calculation_id=uuid.uuid4().hex, project_id=project_id, field_id=field_id, addon_id=addon_id, name=name, created_by=by)
        session.add(row)
        try:
            session.flush()
        except IntegrityError as exc:  # two at the same moment: the index is the lock
            raise Conflict(f"{name} already has a calculation.") from exc
        session.refresh(row)
        return _row(row)


def versions(calculation_id: str) -> list[tuple[int, dict, str, datetime]]:
    with transaction() as session:
        rows = session.scalars(select(CalculationVersion).where(CalculationVersion.calculation_id == calculation_id).order_by(CalculationVersion.version))
        return [(v.version, v.body, v.released_by, v.released_at) for v in rows]


def reading(table_id: str) -> list[tuple[str, str]]:
    """(project, name) of every calculation whose released formula, or the formula of an approved case, names this reference table."""
    own_formula = exists().where(CalculationCase.calculation_id == CalculationModel.calculation_id, CalculationCase.state == "approved",
                                 cast(CalculationCase.body, Text).contains(table_id))
    with transaction() as session:
        query = (
            select(CalculationModel.project_id, CalculationModel.name)
            .join(CalculationVersion, (CalculationVersion.calculation_id == CalculationModel.calculation_id) & (CalculationVersion.version == CalculationModel.released_version))
            .where(CalculationModel.removed_at.is_(None), or_(cast(CalculationVersion.body, Text).contains(table_id), own_formula))
            .order_by(CalculationModel.project_id, CalculationModel.name))
        return [(project_id, name) for project_id, name in session.execute(query)]


def version_body(calculation_id: str, version: int) -> dict:
    with transaction() as session:
        return session.scalars(select(CalculationVersion.body).where(
            CalculationVersion.calculation_id == calculation_id, CalculationVersion.version == version)).one()


def save_draft(project_id: str, calculation_id: str, rev: int, draft: dict | None) -> Row:
    with transaction() as session:
        row = _live(session, project_id, calculation_id, lock=True)
        _check_rev(row, rev)
        row.draft, row.rev = draft, row.rev + 1
        session.flush()
        return _row(row)


def suggest(project_id: str, calculation_id: str, body: dict) -> Row:
    """The agent's formula; it takes the place of the one suggested before and touches neither the draft nor the released version."""
    with transaction() as session:
        row = _live(session, project_id, calculation_id, lock=True)
        row.suggestion, row.rev = body, row.rev + 1
        session.flush()
        return _row(row)


def decide_suggestion(project_id: str, calculation_id: str, rev: int, take: bool) -> Row:
    """`take`: the suggestion becomes the draft (a draft there is replaced). Either way the suggestion is gone."""
    with transaction() as session:
        row = _live(session, project_id, calculation_id, lock=True)
        _check_rev(row, rev)
        if row.suggestion is None:
            raise Conflict(NO_SUGGESTION)
        if take:
            row.draft = row.suggestion
        row.suggestion, row.rev = None, row.rev + 1
        session.flush()
        return _row(row)


def release(project_id: str, calculation_id: str, rev: int, by: str, check) -> Row:
    """Version `n + 1` from the draft. `check(draft)` returns the stored body or raises; it sees the locked row."""
    with transaction() as session:
        row = _live(session, project_id, calculation_id, lock=True)
        _check_rev(row, rev)
        if row.draft is None:
            raise Conflict(NO_DRAFT)
        stored = check(row.draft)
        number = (row.released_version or 0) + 1
        session.add(CalculationVersion(calculation_id=calculation_id, version=number, body=stored, released_by=by))
        row.draft, row.released_version, row.rev = None, number, row.rev + 1
        session.flush()
        return _row(row)


def remove(project_id: str, calculation_id: str) -> None:
    """Ends its results; its versions, cases and old results stay."""
    with transaction() as session:
        row = _live(session, project_id, calculation_id, lock=True)
        now = datetime.now(UTC)
        row.removed_at = now
        session.execute(update(CalculationResult).where(
            CalculationResult.calculation_id == calculation_id, CalculationResult.replaced_at.is_(None)).values(replaced_at=now))


def _check_rev(row: CalculationModel, rev: int) -> None:
    if row.rev != rev:
        raise Conflict(STALE)


def current_results(calculation_ids: Iterable[str]) -> dict[str, list[StoredResult]]:
    ids = list(calculation_ids)
    out: dict[str, list[StoredResult]] = {i: [] for i in ids}
    if not ids:
        return out
    with transaction() as session:
        for r in session.scalars(select(CalculationResult).where(CalculationResult.calculation_id.in_(ids), CalculationResult.replaced_at.is_(None))):
            out[r.calculation_id].append(StoredResult(r.calculation_id, r.company_id, r.year, r.version, r.case_id, r.state, r.result, r.watched))
    return out


def calculated_rows(project_id: str, addon_id: str | None) -> list[tuple[Row, StoredResult]]:
    """The current `calculated` results of the released calculations that fill a field of this schema, of the version released now."""
    with transaction() as session:
        query = (
            select(CalculationModel, CalculationResult)
            .join(CalculationResult, CalculationResult.calculation_id == CalculationModel.calculation_id)
            .where(CalculationModel.project_id == project_id, CalculationModel.removed_at.is_(None), CalculationResult.replaced_at.is_(None),
                   CalculationResult.state == "calculated", CalculationResult.version == CalculationModel.released_version,
                   CalculationModel.addon_id.is_(None) if addon_id is None else CalculationModel.addon_id == addon_id))
        return [(_row(m), StoredResult(r.calculation_id, r.company_id, r.year, r.version, r.case_id, r.state, r.result, r.watched))
                for m, r in session.execute(query)]


def write_results(session, calculation_id: str, fresh: dict[tuple[str, int], tuple[int, str | None, str, dict, list]]) -> int:
    """Makes `fresh` ((company, year) -> version, case, state, result, watched) the current rows; only what differs is written.
    A row that is not in `fresh` any more ends. Returns how many rows were written."""
    current = {(r.company_id, r.year): r for r in session.scalars(select(CalculationResult).where(
        CalculationResult.calculation_id == calculation_id, CalculationResult.replaced_at.is_(None)))}
    now, written, old_ids = datetime.now(UTC), 0, []
    for key, row in current.items():
        wanted = fresh.get(key)
        if wanted is None or (row.version, row.case_id, row.state, row.result, row.watched) != wanted:
            old_ids.append(row.result_id)
    if old_ids:
        session.execute(update(CalculationResult).where(CalculationResult.result_id.in_(old_ids)).values(replaced_at=now))
        session.flush()  # the old row ends before the new one takes its place in the index
    for (company_id, year), (version, case_id, state, result, watched) in fresh.items():
        row = current.get((company_id, year))
        if row is not None and row.result_id not in old_ids:
            continue
        session.add(CalculationResult(calculation_id=calculation_id, company_id=company_id, year=year, version=version, case_id=case_id,
                                      state=state, result=result, watched=watched))
        written += 1
    return written + len(old_ids)


def lock_project(session, project_id: str) -> None:
    """Two steps of one project never write at once: the second waits for the first one's commit."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"{KIND}:{project_id}"})


def finished_last(project_id: str) -> datetime | None:
    with transaction() as session:
        return session.scalar(text(
            "SELECT max(finished_at) FROM jobs WHERE kind = :kind AND status = 'done' AND params->>'project_id' = :project"),
            {"kind": KIND, "project": project_id})


def _case_row(m: CalculationCase) -> CaseRow:
    return CaseRow(m.case_id, m.calculation_id, m.company_id, m.year, m.state, m.author, m.author_id, m.reason, m.body, m.note, m.decided_by)


def _withdraw(session, calculation_id: str, company_id: str, year: int, by: str, state: str = "proposed") -> None:
    """A company, year and calculation has one proposed case and one suggested by the agent: a new one takes the old one's place."""
    session.execute(update(CalculationCase).where(
        CalculationCase.calculation_id == calculation_id, CalculationCase.company_id == company_id, CalculationCase.year == year,
        CalculationCase.state == state).values(state="withdrawn", decided_by=by, decided_at=datetime.now(UTC)))
    session.flush()  # the old row leaves the index before the new one enters it


def add_case(project_id: str, calculation_id: str, company_id: str, year: int, author: Principal, reason: str, body: dict,
             state: Literal["proposed", "suggested"] = "proposed") -> CaseRow:
    """A new case, `proposed` or `suggested` (by the agent). It withdraws the one of its state before for the same company and year."""
    with transaction() as session:
        _live(session, project_id, calculation_id, lock=True)
        _withdraw(session, calculation_id, company_id, year, author.name, state)
        row = CalculationCase(case_id=uuid.uuid4().hex, calculation_id=calculation_id, company_id=company_id, year=year, state=state,
                              author=author.name, author_id=author.user_id, reason=reason, body=body)
        session.add(row)
        session.flush()
        session.refresh(row)
        return _case_row(row)


def list_cases(project_id: str, calculation_id: str, company_id: str | None = None, year: int | None = None) -> list[CaseRow]:
    """Newest first."""
    with transaction() as session:
        _live(session, project_id, calculation_id)
        query = select(CalculationCase).where(CalculationCase.calculation_id == calculation_id)
        if company_id is not None:
            query = query.where(CalculationCase.company_id == company_id)
        if year is not None:
            query = query.where(CalculationCase.year == year)
        return [_case_row(m) for m in session.scalars(query.order_by(CalculationCase.created_at.desc(), CalculationCase.case_id.desc()))]


def cases_in_state(calculation_ids: Iterable[str], state: str) -> list[CaseRow]:
    ids = list(calculation_ids)
    if not ids:
        return []
    with transaction() as session:
        return [_case_row(m) for m in session.scalars(select(CalculationCase).where(
            CalculationCase.calculation_id.in_(ids), CalculationCase.state == state))]


def decide(project_id: str, calculation_id: str, case_id: str, decision: str, by: Principal, note: str | None) -> CaseRow:
    """One step of a case's life. A case that is `rejected`, `withdrawn` or `ended` never changes again."""
    wanted, new_state = DECISIONS[decision]
    with transaction() as session:
        _live(session, project_id, calculation_id, lock=True)  # one decision of a calculation at a time
        case = session.scalar(select(CalculationCase).where(
            CalculationCase.calculation_id == calculation_id, CalculationCase.case_id == case_id).with_for_update())
        if case is None:
            raise NotFound(f"Case {case_id} not found.")
        if case.state != wanted:
            raise Conflict(f"This case is {case.state}: it cannot be decided with “{decision}”.")
        if decision in ("approve", "reject") and needs_second_person(by.user_id, [case.author_id], by.approves_own):
            raise Conflict(SECOND_PERSON)
        if decision == "withdraw" and not by.approves_own and not is_author(by.user_id, [case.author_id]):
            raise Conflict(AUTHOR_ONLY)
        now = datetime.now(UTC)
        if decision == "approve":
            session.execute(update(CalculationCase).where(
                CalculationCase.calculation_id == calculation_id, CalculationCase.company_id == case.company_id, CalculationCase.year == case.year,
                CalculationCase.state == "approved").values(state="ended", decided_by=by.name, decided_at=now))
            session.flush()
        if decision == "take":
            _withdraw(session, calculation_id, case.company_id, case.year, by.name)
            case.author, case.author_id = by.name, by.user_id
        case.state, case.decided_by, case.decided_at, case.note = new_state, by.name, now, note
        session.flush()
        return _case_row(case)
