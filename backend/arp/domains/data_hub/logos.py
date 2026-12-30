"""Company logos (spec company-logos): reads a clone of the logo folder, keeps `company_logos` equal to it and finds the logos
of the companies a screen shows.

A company gets a logo only by an identifier, never by its name: a wrong logo is worse than none."""

from __future__ import annotations

import csv
import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.companies import normalise_identifier, registry_ids
from arp.db.models import CompanyIdentifier, IdScheme
from arp.db.postgres_models import CompanyLogoModel

COLUMNS = ["file", "name", "isin", "lei", "cik", "wide", "source_url", "fetched_on"]
SCHEMES = {"isin": IdScheme.ISIN, "lei": IdScheme.LEI, "cik": IdScheme.CIK}  # in the order they decide
MAX_BYTES = 20_000
SIZE = (56, 56)


class BadFolder(ValueError):
    """What is wrong with the folder, as the person who loads it reads it."""


class Logo(NamedTuple):
    image: bytes
    wide: bool
    source_url: str
    fetched_on: date


@dataclass(frozen=True)
class LogoRow:
    identifiers: dict[IdScheme, list[str]]  # as the registry stores them
    logo: Logo


@dataclass
class LoadCount:
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    removed: int = 0
    without_company: int = 0
    left_out: int = 0

    def __str__(self) -> str:
        return (f"{self.new} new, {self.changed} changed, {self.unchanged} unchanged, {self.removed} removed, "
                f"{self.without_company} without a company, {self.left_out} left out")


# --- the folder ---


def read_folder(folder: Path) -> list[LogoRow]:
    """Every row of `logos.csv` with its picture. Raises `BadFolder` on the first fault."""
    path = folder / "logos.csv"
    if not path.is_file():
        raise BadFolder(f"No logos.csv in {folder}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        lines = csv.DictReader(file, restval="")
        if lines.fieldnames != COLUMNS:
            raise BadFolder("logos.csv: wrong columns")
        rows = []
        for cells in lines:
            try:
                rows.append(_row(cells, folder / "logos"))
            except BadFolder as fault:
                raise BadFolder(f"logos.csv line {lines.line_num}: {fault}") from None
    return rows


def _row(cells: dict[str, str], pictures: Path) -> LogoRow:
    given = {scheme: [normalise_identifier(scheme, value) for value in cells[column].split()] for column, scheme in SCHEMES.items()}
    identifiers = {scheme: [value for value in values if value] for scheme, values in given.items()}
    if not any(identifiers.values()):
        raise BadFolder("no identifier")
    image = _picture(cells["file"], pictures)
    fetched_on = _day(cells["fetched_on"])
    if cells["wide"] not in ("true", "false"):
        raise BadFolder("wide is not true or false")
    return LogoRow(identifiers, Logo(image, cells["wide"] == "true", cells["source_url"], fetched_on))


def _picture(name: str, pictures: Path) -> bytes:
    if not re.fullmatch(r"[a-z0-9_-]+\.webp", name):
        raise BadFolder("bad file name")
    if not (pictures / name).is_file():
        raise BadFolder(f"{name} is missing")
    data = (pictures / name).read_bytes()
    try:
        with Image.open(BytesIO(data), formats=["WEBP"]) as image:
            image.load()  # a picture that is cut off opens, but cannot be drawn
            size = image.size
    except OSError:
        raise BadFolder(f"{name} is not WebP") from None
    if len(data) > MAX_BYTES:
        raise BadFolder(f"{name} is larger than {MAX_BYTES} bytes")
    if size != SIZE:
        raise BadFolder(f"{name} is not {SIZE[0]} x {SIZE[1]} px")
    return data


def _day(value: str) -> date:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise BadFolder("bad date") from None
    if day.isoformat() != value:  # Python also reads 20261230
        raise BadFolder("bad date")
    return day


# --- the load ---


def load(session: Session, rows: list[LogoRow], *, dry_run: bool = False) -> LoadCount:
    """Makes the table equal to `rows`, so that a logo the folder no longer has goes away. A dry run only counts."""
    wanted, count = _by_company(session, rows)
    stored = {row.company_id: row for row in session.scalars(select(CompanyLogoModel))}
    for company_id, logo in wanted.items():
        row = stored.get(company_id)
        if row is None:
            count.new += 1
            if not dry_run:
                session.add(CompanyLogoModel(company_id=company_id, **logo._asdict()))
        elif logo == (row.image, row.wide, row.source_url, row.fetched_on):
            count.unchanged += 1
        else:
            count.changed += 1
            if not dry_run:
                row.image, row.wide, row.source_url, row.fetched_on = logo
    for company_id in stored.keys() - wanted.keys():
        count.removed += 1
        if not dry_run:
            session.delete(stored[company_id])
    return count


def _by_company(session: Session, rows: list[LogoRow]) -> tuple[dict[UUID, Logo], LoadCount]:
    """The logo of each company, and how many rows named no company or were left out."""
    owners = {scheme: _owners(session, scheme, [value for row in rows for value in row.identifiers[scheme]]) for scheme in SCHEMES.values()}
    wanted: dict[UUID, Logo] = {}
    count = LoadCount()
    for row in rows:
        found = _companies(row, owners)
        if not found:
            count.without_company += 1
        elif len(found) > 1 or found <= wanted.keys():
            count.left_out += 1
        else:
            wanted[found.pop()] = row.logo
    return wanted, count


def _companies(row: LogoRow, owners: dict[IdScheme, dict[str, UUID]]) -> set[UUID]:
    """The companies that the first scheme with a hit names."""
    for scheme, values in row.identifiers.items():
        if found := {owners[scheme][value] for value in values if value in owners[scheme]}:
            return found
    return set()


def _owners(session: Session, scheme: IdScheme, values: list[str]) -> dict[str, UUID]:
    i = CompanyIdentifier
    found = session.execute(select(i.value, i.company_id).where(i.scheme == str(scheme), i.value.in_(values), i.valid_to.is_(None)))
    return {value: company_id for value, company_id in found}


# --- the query ---


def logos_of(session: Session, refs: Collection[str]) -> dict[str, CompanyLogoModel]:
    """The logo behind each ref, which is a registry id (also of a company merged away), an older company key or an ISIN. A ref
    without a logo is left out. The number of SQL statements does not depend on `refs`."""
    isins = {ref: normalise_identifier(IdScheme.ISIN, ref) for ref in refs}
    owners = _owners(session, IdScheme.ISIN, list(isins.values()))
    companies = {ref: owners[isin] for ref, isin in isins.items() if isin in owners} | registry_ids(session, refs)
    logos = {row.company_id: row for row in session.scalars(select(CompanyLogoModel).where(CompanyLogoModel.company_id.in_(set(companies.values()))))}
    return {ref: logos[company_id] for ref, company_id in companies.items() if company_id in logos}
