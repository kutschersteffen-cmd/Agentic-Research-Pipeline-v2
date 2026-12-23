"""The engagement list as a file (spec `engagement-desk`, slice 1): reading an uploaded xlsx or csv, comparing it with the
stored list, and writing the xlsx. Nothing here stores anything."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import NamedTuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.core.csv_safe import csv_text
from arp.core.zip_guard import check_zip
from arp.db.companies import normalise_identifier
from arp.domains.stewardiq.desk.lists import DeskError, EngagementList, Entry
from arp.domains.stewardiq.desk.themes import INDIVIDUAL, THEMES, theme_named
from arp.domains.stewardiq.war_room import _rows

_COLUMNS = {
    "isin": "isin", "lei": "lei", "company": "company", "theme": "themes", "themes": "themes", "lead": "lead",
    "individual theme": "individual_theme",
}


class Names(NamedTuple):
    """What the check page calls things, by id."""

    companies: dict[str, str]  # those on the list
    themes: dict[str, str] = {theme_id: theme.name for theme_id, theme in THEMES.items()}


@dataclass
class FileRow:
    row: int  # its line in the file, the header is 1
    isin: str = ""
    lei: str = ""
    company: str = ""
    themes: str = ""
    individual_theme: str = ""
    lead: str = ""

    def identifiers(self) -> list[tuple[str, str]]:
        """What the row is matched by, the ISIN first; never the name."""
        return [(scheme, normalise_identifier(scheme, value)) for scheme, value in (("ISIN", self.isin), ("LEI", self.lei)) if value]


class ListItem(BaseModel):
    """One company as `load` takes it."""

    company_uuid: str
    themes: list[str]
    individual_theme: str | None = None
    lead: str | None = None


class FileChange(BaseModel):
    """One open case of the check page. `entry` is the item to load when the file's choice is taken."""

    row: int | None
    company_uuid: str | None
    name: str
    change: str
    detail: str
    file_themes: list[str]
    choices: list[str]
    default: str
    entry: ListItem | None = None


class ListCheck(BaseModel):
    version: int
    rows: int
    on_list: int = 0
    new: int = 0
    not_held: int | None = 0  # null for a user who may not see holdings
    taken_off: int = 0
    changes: list[FileChange] = []
    entries: list[ListItem] = []


# --- reading ---


def _lines(data: bytes, file_name: str) -> Iterable[tuple]:
    if file_name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            check_zip(data)
            return list(load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True))
        except Exception as exc:  # openpyxl raises a different error for each kind of bad file
            raise DeskError(422, "The file could not be read.") from exc
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:  # Excel on Windows saves csv in its own code page
        text = data.decode("cp1252", errors="replace")
    header = text.partition("\n")[0]
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";" if header.count(";") > header.count(",") else ","))


def read_file(data: bytes, file_name: str) -> list[FileRow]:
    lines = list(_lines(data, file_name))
    header = [_COLUMNS.get(str(cell or "").strip().lower()) for cell in lines[0]] if lines else []
    if "themes" not in header or not {"isin", "lei"} & set(header):
        raise DeskError(422, "The file needs a column ISIN or LEI and a column Theme.")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        cells = {name: " ".join(str(cell).split()) for name, cell in zip(header, line, strict=False) if name and cell is not None}
        if any(cells.values()):
            rows.append(FileRow(number, **cells))
    return rows


def match(session: Session, rows: list[FileRow]) -> dict[int, tuple[str, str]]:
    """The registry company (id, name) of each file row that names one, by the row's number."""
    wanted = sorted({value for row in rows for _, value in row.identifiers()})
    found = {(r["scheme"], r["value"]): (r["id"], r["name"]) for r in _rows(session, """
        SELECT i.scheme, i.value, c.id, c.name FROM company_identifiers i JOIN companies c ON c.id = i.company_id
        WHERE i.scheme IN ('ISIN', 'LEI') AND i.valid_to IS NULL AND i.value IN :wanted""", wanted=wanted)} if wanted else {}
    return {row.row: company for row in rows if (company := next((found[key] for key in row.identifiers() if key in found), None))}


# --- comparing ---


@dataclass
class _FileCompany:
    """What the file says about one company, all its rows together."""

    row: int
    company_uuid: str
    name: str
    themes: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    individual_theme: str | None = None
    lead: str | None = None

    def item(self) -> ListItem:
        return ListItem(company_uuid=self.company_uuid, themes=self.themes, individual_theme=self.individual_theme, lead=self.lead)

    def change(self, change: str, detail: str, choices: list[str], default: str, entry: ListItem | None = None) -> FileChange:
        return FileChange(row=self.row, company_uuid=self.company_uuid, name=self.name, change=change, detail=detail,
                          file_themes=self.themes, choices=choices, default=default, entry=entry or self.item())


def _by_company(rows: list[FileRow], matched: dict[int, tuple[str, str]], names: Names) -> list[_FileCompany]:
    companies: dict[str, _FileCompany] = {}
    for row in rows:
        if row.row not in matched:
            continue
        company_uuid, name = matched[row.row]
        company = companies.setdefault(company_uuid, _FileCompany(row.row, company_uuid, name))
        for word in filter(None, (w.strip() for w in re.split("[;,]", row.themes))):
            theme = theme_named(word, names.themes)
            known, value = (company.themes, theme) if theme else (company.unknown, word)
            if value not in known:
                known.append(value)
        company.individual_theme = company.individual_theme or row.individual_theme or None
        company.lead = company.lead or row.lead or None
    return list(companies.values())


def _settle_individual(company: _FileCompany, listed: Entry | None) -> bool:
    """`Individual` takes its text from the file, else from the list. Without one the theme comes off; true then."""
    if INDIVIDUAL not in company.themes:
        company.individual_theme = None
        return False
    company.individual_theme = company.individual_theme or (listed.individual_theme if listed else None)
    if company.individual_theme:
        return False
    company.themes.remove(INDIVIDUAL)
    return True


def _theme_cases(company: _FileCompany, listed: Entry | None, no_text: bool, names: Names) -> list[FileChange]:
    """The open cases about themes; `no_text`: `Individual` had none."""
    all_themes = [*names.themes.values(), "Ignore"]
    without_individual = [t for t in all_themes if t != names.themes[INDIVIDUAL]]
    cases = [company.change("Unknown theme", word, all_themes, "Ignore") for word in company.unknown]
    if no_text:
        cases.append(company.change("Unknown theme", "Individual (no text)", without_individual, "Ignore"))
    if not (company.themes or cases or listed):
        cases.append(company.change("Unknown theme", "No theme", without_individual, "Ignore"))
    return cases


def _joined(themes: list[str], names: Names) -> str:
    return ", ".join(names.themes[t] for t in themes)


def _listed_company(check: ListCheck, company: _FileCompany, listed: Entry, by_a_person: bool, names: Names) -> None:
    """A company already on the list: the file's themes win unless a person set them, its lead always does."""
    check.on_list += 1
    kept = ListItem(**listed.model_dump(include={"company_uuid", "themes", "individual_theme"}), lead=company.lead)
    same = not company.themes or (set(company.themes) == set(listed.themes) and company.individual_theme == listed.individual_theme)
    if same or by_a_person:
        check.entries.append(kept)
    else:
        check.entries.append(company.item())
    if not same and by_a_person:
        detail = f"List: {_joined(listed.themes, names)}. File: {_joined(company.themes, names)}."
        check.changes.append(company.change("Themes differ", detail, ["Keep my change", "Use file"], "Keep my change"))


def _new_company(check: ListCheck, company: _FileCompany, held: set[str] | None, names: Names) -> None:
    if held is not None and company.company_uuid not in held:
        check.not_held = (check.not_held or 0) + 1
        check.changes.append(company.change("Not held", _joined(company.themes, names), ["Add", "Leave out"], "Leave out"))
        return
    check.new += 1
    if company.themes:
        check.entries.append(company.item())


def compare(rows: list[FileRow], matched: dict[int, tuple[str, str]], lst: EngagementList, held: set[str] | None,
            names: Names) -> ListCheck:
    """The file against the list, with every default taken. `held` is None for a user who may not see holdings."""
    check = ListCheck(version=lst.version, rows=len(rows), not_held=None if held is None else 0)
    companies = _by_company(rows, matched, names)
    for row in rows:
        if row.row not in matched:
            check.changes.append(FileChange(
                row=row.row, company_uuid=None, name=row.company or row.isin or row.lei, change="Not found",
                detail=row.isin or row.lei, file_themes=[], choices=["Leave out"], default="Leave out"))
    for company in companies:
        listed = lst.entry(company.company_uuid)
        no_text = _settle_individual(company, listed)
        if listed:
            _listed_company(check, company, listed, lst.themes_set_by_a_person(listed.company_uuid), names)
        else:
            _new_company(check, company, held, names)
        check.changes += _theme_cases(company, listed, no_text, names)
    in_file = {company.company_uuid for company in companies}
    for entry in lst.entries:
        if entry.company_uuid not in in_file:
            check.taken_off += 1
            check.changes.append(FileChange(
                row=None, company_uuid=entry.company_uuid, name=names.companies.get(entry.company_uuid, ""), change="Taken off",
                detail=_joined(entry.themes, names), file_themes=[], choices=["Take off", "Keep"], default="Keep"))
    return check


# --- writing ---


def list_xlsx(year: int, companies: list[dict], with_holdings: bool, theme_names: dict[str, str]) -> bytes:
    """The list as a file that `read_file` takes again."""
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = f"Engagement list {year}"
    header = ["Company", "ISIN", "LEI", "Themes", "Individual theme", "Lead", f"State in {year}", "Engaged on", f"Contacts in {year}"]
    sheet.append([*header, "Stage", "Held EUR"] if with_holdings else [*header, "Stage"])
    for c in companies:
        cells = [c["name"], c["isin"], c["lei"], "; ".join(theme_names[t] for t in c["themes"]), c["individual_theme"], c["lead"],
                 _STATE_WORDS[c["state"]], c["engaged_on"]]
        row = [csv_text(cell) for cell in cells] + [c["contacts"][str(year)], c["stage"] or "Not started"]
        sheet.append([*row, c["held_eur"]] if with_holdings else row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


_STATE_WORDS = {"engaged": "Engaged", "written": "Written, no reply", "none": "Not yet"}
