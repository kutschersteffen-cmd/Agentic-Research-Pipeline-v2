"""Changing a project's setup: its company sources and its run and page settings (spec argus-project-screens, decisions 1-4)."""

from __future__ import annotations

import csv
import io
import uuid
from collections import defaultdict

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.argus.companies import parse_rows
from arp.db.companies import normalise_identifier
from arp.db.company_merge import not_merged_away
from arp.db.fields import SchemaRegistry
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import SecurityModel
from arp.db.session import transaction
from arp.domains.argus.companies import company_lists
from arp.domains.argus.projects import store
from arp.domains.argus.projects.documents import companies_with_document
from arp.domains.argus.projects.model import OWN_LIST, Project, ProjectSetup, SetupPatch, Source
from arp.domains.argus.projects.sources import THEMES, source_companies
from arp.domains.argus.projects.store import Invalid


class SourceList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[Source]


class SourceCount(BaseModel):
    label: str
    companies: int


class SetupPreview(BaseModel):
    companies: int
    duplicates: int
    without_report: int
    sources: list[SourceCount]


class FoundCompany(BaseModel):
    company_id: str
    name: str


class ResolvedCompanies(BaseModel):
    found: list[FoundCompany]
    not_found: list[str]
    unclear: list[str]


# --- checking what was sent ------------------------------------------------------------------------------------------


def _themes_on_offer(project: Project) -> dict[str | None, Source]:
    """The themes the project may use: its own in the project `themes`, elsewhere those that project has taken."""
    themes = project if project.project_id == THEMES else store.get_project(THEMES)
    return {s.id: s for s in themes.setup.sources
            if s.kind == "theme" and (project.project_id == THEMES or s.id in themes.setup.themes_taken)}


def checked_sources(session: Session, project: Project, sources: list[Source]) -> list[Source]:
    """The sources as they are stored: lists and themes with the names and companies ARP holds for them. A source the
    project has already stays allowed when its list or theme is gone."""
    if sum(s.kind == "companies" for s in sources) > 1:
        raise Invalid("Put all single companies into one source.")
    kinds = {s.kind for s in sources}
    stored = {(s.kind, s.id): s for s in project.setup.sources}
    lists = {x.id: x.name for x in company_lists(session)} if "list" in kinds else {}
    themes = _themes_on_offer(project) if "theme" in kinds else {}

    def checked(s: Source) -> Source:
        old = stored.get((s.kind, s.id))
        if s.kind == "companies":
            return Source(kind="companies", label=s.label or OWN_LIST, company_ids=store.registry_ids(session, s.company_ids))
        if s.kind == "list":
            if s.id not in lists and old is None:
                raise Invalid(f"Unknown company list: {s.id}.")
            return Source(kind="list", id=s.id, label=lists.get(s.id) or old.label)
        if s.id not in themes and old is None:
            raise Invalid(f"Unknown theme: {s.id}.")
        return themes.get(s.id) or old

    unique = {(s.kind, s.id): checked(s) for s in sources}
    return list(unique.values())


def _check_field(project: Project, field_id: str) -> None:
    registry = SchemaRegistry()
    refs = [ref for ref in (project.schema_ref, *(a.schema_ref for a in project.addons)) if ref]
    if not any(f.field_id == field_id for ref in refs for f in registry.get(ref.schema_id, ref.version).fields):
        raise Invalid("Unknown field.")


def _check_bonds(session: Session, bonds: list[str]) -> None:
    known = set(session.scalars(select(SecurityModel.security_id).where(SecurityModel.security_id.in_(bonds))))
    if any(b not in known for b in bonds):
        raise Invalid("Unknown bond.")


def save_setup(project_id: str, patch: SetupPatch, by: str) -> Project:
    """Changes only the keys the caller sent and writes the project's companies anew."""
    project = store.get_project(project_id)
    given = {key: getattr(patch, key) for key in patch.model_fields_set}
    with transaction() as session:
        if "sources" in given:
            given["sources"] = checked_sources(session, project, patch.sources)
        if "bonds" in given:
            given["bonds"] = list(dict.fromkeys(patch.bonds))
            _check_bonds(session, given["bonds"])
    if patch.revenue_share_field:
        _check_field(project, patch.revenue_share_field)

    def change(stored: ProjectSetup) -> ProjectSetup:
        new = stored.model_copy(update=given)
        kept = {s.id for s in new.sources if s.kind == "theme"}
        return new.model_copy(update={"themes_taken": [t for t in new.themes_taken if t in kept]})

    return store.update_project(project_id, by, setup=change)


def preview(project_id: str, sources: list[Source]) -> SetupPreview:
    """What these sources would bring, before anyone saves them."""
    project = store.get_project(project_id)
    with transaction() as session:
        checked = checked_sources(session, project, sources)
        per_source = [source_companies(session, s) for s in checked]
    companies = {i for ids in per_source for i in ids}
    have = companies_with_document(list(companies), project.document_kinds)
    return SetupPreview(
        companies=len(companies), duplicates=sum(map(len, per_source)) - len(companies), without_report=len(companies - have),
        sources=[SourceCount(label=s.label, companies=len(ids)) for s, ids in zip(checked, per_source, strict=True)])


# --- the hand-over from Theme Lab ------------------------------------------------------------------------------------


def add_theme(project_id: str, theme: Source, by: str) -> Project:
    """Stores a theme Theme Lab sent and takes it at once: it replaces the same version and every earlier one."""
    taxonomy = f"{theme.id.rsplit(':', 1)[0]}:"

    def change(stored: ProjectSetup) -> ProjectSetup:
        replaced = {s.id for s in stored.sources if s.kind == "theme" and s.id.startswith(taxonomy)}
        return stored.model_copy(update={
            "sources": [*(s for s in stored.sources if s.kind != "theme" or s.id not in replaced), theme],
            "themes_taken": [*(t for t in stored.themes_taken if t not in replaced), theme.id]})

    return store.update_project(project_id, by, setup=change)


# --- a list of companies from a file ---------------------------------------------------------------------------------

_COLUMNS = ("company_id", "isin", "cik", "ticker", "name")  # in the order they are tried
_SCHEMES = {"isin": IdScheme.ISIN, "cik": IdScheme.CIK, "ticker": IdScheme.TICKER}


def _comma_line(cells: list[str]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="").writerow(cells)
    return out.getvalue()


def _file_rows(filename: str, data: bytes) -> list[dict[str, str]]:
    """The file's rows by column. A text file, or a CSV without a header it knows, holds one entry per line, and an entry
    may be any of the columns."""
    try:
        text = data.decode("utf-8-sig")
        header = next(csv.reader(text.splitlines()[:1]), [])
        if len(header) == 1 and ";" in header[0]:  # a CSV as a spreadsheet with a decimal comma writes it
            text = "\n".join(_comma_line(r) for r in csv.reader(text.splitlines(), delimiter=";"))
            header, data = next(csv.reader(text.splitlines()[:1]), []), text.encode()
        if filename.lower().endswith(".csv") and {h.strip().lower() for h in header} & set(_COLUMNS):
            return parse_rows(filename, data)
    except (ValueError, csv.Error) as exc:
        raise Invalid("The file could not be read. Use a CSV or a text file.") from exc
    return [dict.fromkeys(_COLUMNS, line.strip().strip('"')) for line in text.splitlines() if line.strip().strip('"')]


def _key(column: str, value: str) -> str:
    if column in _SCHEMES:
        return normalise_identifier(_SCHEMES[column], value)
    return value.strip().lower()


def _lookup(session: Session, rows: list[dict[str, str]]) -> dict[tuple[str, str], set[uuid.UUID]]:
    """(column, key) -> the companies of the register it names, for every value of the rows."""
    wanted = {c: {_key(c, r[c]) for r in rows if r.get(c)} for c in _COLUMNS}
    found: dict[tuple[str, str], set[uuid.UUID]] = defaultdict(set)
    by_name = func.lower(Company.name)
    for company_id, name in session.execute(select(Company.id, by_name).where(by_name.in_(wanted["name"]), not_merged_away())):
        found["name", name].add(company_id)
    ids = {k for k in wanted["company_id"] if _is_uuid(k)}
    for company_id in session.scalars(select(Company.id).where(Company.id.in_(ids), not_merged_away())):
        found["company_id", str(company_id)].add(company_id)
    for column, scheme in _SCHEMES.items():
        for value, company_id in session.execute(select(CompanyIdentifier.value, CompanyIdentifier.company_id).where(
                CompanyIdentifier.scheme == str(scheme), CompanyIdentifier.valid_to.is_(None), CompanyIdentifier.value.in_(wanted[column]))):
            found[column, value].add(company_id)
    return found


def _is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def resolve_file(project_id: str, filename: str, data: bytes) -> ResolvedCompanies:
    """Matches each row of a file with the register by the first of its columns that names a company; stores nothing."""
    if not filename.lower().endswith((".csv", ".txt")):
        raise Invalid("The file could not be read. Use a CSV or a text file.")
    store.get_project(project_id)  # 404 for an unknown project
    rows = _file_rows(filename, data)
    matched: dict[uuid.UUID, None] = {}
    not_found, unclear = [], []
    with transaction() as session:
        found = _lookup(session, rows)
        for row in rows:
            hits = next((h for c in _COLUMNS if row.get(c) and (h := found.get((c, _key(c, row[c]))))), set())
            label = row.get("name") or next((row[c] for c in _COLUMNS if row.get(c)), "")
            if len(hits) == 1:
                matched.update(dict.fromkeys(hits))
            elif label:
                (unclear if hits else not_found).append(label)
        names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(matched))).all())
    return ResolvedCompanies(
        found=[FoundCompany(company_id=str(i), name=names[i]) for i in matched], not_found=not_found, unclear=unclear)


