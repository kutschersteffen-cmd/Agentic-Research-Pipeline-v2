"""The tables of the calculations: read them and change them. Every change of a calculation raises `rev` in one transaction."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from arp.db.calculation_models import CalculationModel, CalculationResult, CalculationVersion
from arp.db.session import transaction
from arp.domains.argus.projects.store import Conflict, NotFound

KIND = "project_calculations"
STALE = "Someone else changed this calculation. Load it again."
NO_DRAFT = "There is no draft to release."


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


def result_of(calculation_id: str, company_id: str, year: int) -> dict | None:
    with transaction() as session:
        return session.scalar(select(CalculationResult.result).where(
            CalculationResult.calculation_id == calculation_id, CalculationResult.company_id == company_id, CalculationResult.year == year,
            CalculationResult.replaced_at.is_(None)))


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
