"""The table `projects`: read a project, change it. Every change reads the row FOR UPDATE, validates, writes and raises
`rev` in one transaction, so two writers never lose each other's change (spec argus-projects, decision 1)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from itertools import count

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from arp.argus.profiles import ProfileOverrides, check_models
from arp.db.models import Company
from arp.db.postgres_models import ProjectModel
from arp.db.session import transaction
from arp.domains.argus.projects.model import (
    DEFAULT_KINDS,
    OWN_LIST,
    PROJECTS,
    Addon,
    Project,
    ProjectPatch,
    ProjectSetup,
    ReviewRules,
    Source,
)
from arp.domains.argus.projects.sources import members
from arp.schemas.datapoints import SchemaRef


class ProjectError(Exception):
    """An error the API returns as `status_code` with `str(self)` as the detail."""

    status_code = 400


class NotFound(ProjectError):
    status_code = 404


class Conflict(ProjectError):
    status_code = 409


class Invalid(ProjectError):
    status_code = 422


def _setup(row: ProjectModel) -> ProjectSetup:
    """The stored setup. A project whose setup nobody has written reads its companies as one list of single companies."""
    if row.setup or not row.universe:
        return ProjectSetup.model_validate(row.setup)
    return ProjectSetup(sources=[Source(kind="companies", label=OWN_LIST, company_ids=row.universe)])


def _project(row: ProjectModel) -> Project:
    return Project(
        project_id=row.project_id, name=row.name, universe=row.universe, document_kinds=row.document_kinds,
        settings=row.settings, schema_ref=row.schema_ref, source_schema_ref=row.source_schema_ref, review=row.review,
        addons=[Addon.model_validate(a) for a in row.addons if not a.get("removed")], setup=_setup(row), rev=row.rev)


def _ensure_rows(session) -> None:
    """The four first projects, which the migration inserts; a database emptied since (a test's reset) gets them back."""
    if session.scalar(select(func.count()).where(ProjectModel.project_id.in_(PROJECTS))) == len(PROJECTS):
        return  # an insert that adds nothing still counts as a write to the table
    session.execute(
        insert(ProjectModel).values([{"project_id": pid, "name": name, "document_kinds": [str(k) for k in DEFAULT_KINDS.get(pid, [])]} for pid, name in PROJECTS.items()])
        .on_conflict_do_nothing(index_elements=["project_id"]))


def list_projects() -> list[Project]:
    with transaction() as session:
        _ensure_rows(session)
        rows = {r.project_id: r for r in session.scalars(select(ProjectModel))}
        first = [rows.pop(pid) for pid in PROJECTS]
        return [_project(r) for r in [*first, *sorted(rows.values(), key=lambda r: r.name.lower())]]


def create_project(name: str, by: str) -> Project:
    """A new, empty project. Its id is made from the name (`Water Risk` -> `water-risk`) and never changes; `new` is the
    address of the form, so no project gets it."""
    with transaction() as session:
        _ensure_rows(session)
        session.execute(text("LOCK TABLE projects IN SHARE ROW EXCLUSIVE MODE"))  # two people adding the same name: the second is told
        taken = {pid: n for pid, n in session.execute(select(ProjectModel.project_id, ProjectModel.name))}
        if name.lower() in {n.lower() for n in taken.values()}:
            raise Conflict(f"There is already a project named {name}.")
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"
        ids = (slug if n == 1 else f"{slug}-{n}" for n in count(1))
        row = ProjectModel(project_id=next(i for i in ids if i != "new" and i not in taken), name=name, updated_by=by)
        session.add(row)
        session.flush()
        session.refresh(row)  # the columns the database fills
        return _project(row)


def get_project(project_id: str) -> Project:
    with transaction() as session:
        return _project(_locked(session, project_id, lock=False))


def stored_addons(project_id: str) -> list[dict]:
    """The project's add-on entries as stored, removed ones included."""
    with transaction() as session:
        return list(_locked(session, project_id, lock=False).addons)


def _locked(session, project_id: str, *, lock: bool = True) -> ProjectModel:
    _ensure_rows(session)
    query = select(ProjectModel).where(ProjectModel.project_id == project_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound(f"Project {project_id} not found.")
    return row


def registry_ids(session, universe: list[str]) -> list[str]:
    """`universe` without repeats; every id must be a company of the registry."""
    ids = list(dict.fromkeys(universe))
    try:
        keys = [uuid.UUID(i) for i in ids]
    except ValueError as exc:
        raise Invalid("A company id is not a registry company id.") from exc
    known = set(session.scalars(select(Company.id).where(Company.id.in_(keys))))
    missing = [i for i, k in zip(ids, keys, strict=True) if k not in known]
    if missing:
        raise Invalid(f"Not in the company registry: {', '.join(missing)}.")
    return [str(k) for k in keys]


def _only_companies(setup: ProjectSetup, ids: list[str]) -> ProjectSetup:
    """The setup with `ids` in place of every source."""
    return setup.model_copy(update={"sources": [Source(kind="companies", label=OWN_LIST, company_ids=ids)] if ids else [], "themes_taken": []})


def _write_setup(session, row: ProjectModel, setup: ProjectSetup) -> None:
    row.setup = setup.model_dump(mode="json")
    row.universe = members(session, row.project_id, setup)


def refresh_universe(project_id: str) -> Project:
    """Looks the project's sources up again, so a list's new holdings join and sold ones leave. Nobody edited the project,
    so who changed it last stays."""
    with transaction() as session:
        row = _locked(session, project_id)
        if (now := members(session, project_id, _setup(row))) != row.universe:
            row.universe = now
            session.flush()
        return _project(row)


def _fixed_models(settings: ProfileOverrides) -> None:
    try:
        check_models(settings)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc


def update_project(
    project_id: str,
    by: str,
    *,
    patch: ProjectPatch | None = None,
    schema_ref: SchemaRef | None = None,
    source_schema_ref: SchemaRef | None = None,
    review: ReviewRules | None = None,
    addons: Callable[[list[dict]], list[dict]] | None = None,
    setup: Callable[[ProjectSetup], ProjectSetup] | None = None,
    require: Callable[[Project], None] | None = None,
) -> Project:
    """Applies the given changes to one project in one transaction. `rev` rises by 1 when `settings`, `schema_ref` or
    `review` end up different from what was stored. `require(project)` may raise to refuse the change (it sees the locked
    row), so a caller's own check and the write cannot be separated by another writer. `addons(stored)` gets the stored
    add-on entries, removed ones included, and returns the new list; `setup(stored)` returns the new setup, and the
    companies of its sources become `universe`. Neither raises `rev`."""
    with transaction() as session:
        row = _locked(session, project_id)
        if require is not None:
            require(_project(row))
        patch = patch or ProjectPatch()
        if patch.name is not None:
            row.name = patch.name
        if patch.universe is not None:
            _write_setup(session, row, _only_companies(_setup(row), registry_ids(session, patch.universe)))
        if patch.document_kinds is not None:
            row.document_kinds = [str(k) for k in dict.fromkeys(patch.document_kinds)]
        changed = False
        if patch.settings is not None:
            _fixed_models(patch.settings)
            settings = patch.settings.model_dump(mode="json")
            changed |= settings != _project(row).settings.model_dump(mode="json")
            row.settings = settings
        if schema_ref is not None:
            ref = schema_ref.model_dump()
            changed |= ref != row.schema_ref
            row.schema_ref = ref
            row.source_schema_ref = source_schema_ref.model_dump() if source_schema_ref else row.source_schema_ref
        if review is not None:
            rules = review.model_dump()
            changed |= rules != row.review
            row.review = rules
        if setup is not None:
            _write_setup(session, row, setup(_setup(row)))
        if addons is not None:
            row.addons = addons(list(row.addons))
        if changed:
            row.rev += 1
        row.updated_at = datetime.now(UTC)
        row.updated_by = by
        session.flush()
        return _project(row)
