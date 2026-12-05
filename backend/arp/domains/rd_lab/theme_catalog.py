"""The theme catalog: candidates for themes with their sources, kept free of duplicates (spec theme-catalog, slice 1).

One JSON document per candidate in `app_documents`, namespace `theme_catalog`. A row (from a CSV file, a taxonomy or
the radar) is matched to an existing candidate by Wikidata id, then by normalised name; no match makes a new candidate.
`Catalog` holds the candidates in memory and decides; `import_rows` is the only function that reads or writes the store.
"""

from __future__ import annotations

import copy
import csv
import io
import re
from bisect import insort
from dataclasses import dataclass
from importlib.resources import files
from typing import NamedTuple

from arp.core.nace import exiobase_sector_codes, sector_name
from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import new_id, now_iso
from arp.schemas.taxonomy import Taxonomy

NAMESPACE = "theme_catalog"
CANDIDATE, DRAFTED, FAILED, MERGED = "candidate", "drafted", "failed", "merged"
STATUSES = (CANDIDATE, DRAFTED, FAILED, MERGED)
CSV_HEADER = ["name", "description", "source", "source_url", "wikidata_id"]
_WIKIDATA_ID = re.compile(r"^Q[1-9][0-9]*$")


class CatalogError(Exception):
    """A user error; `str(self)` is the line the CLI prints."""


@dataclass(frozen=True)
class Row:
    """One theme name from one source. `taxonomy_id` is set for rows that come from a taxonomy."""

    name: str
    source: str
    url: str = ""
    description: str = ""
    wikidata_id: str | None = None
    taxonomy_id: str | None = None


@dataclass(frozen=True)
class ImportResult:
    new: int
    added: int

    def line(self) -> str:
        return f"imported {self.new + self.added} rows: {self.new} new, {self.added} added to existing"


def normalise(name: str) -> str:
    """Casefolded, `&` read as `and`, every run of other characters one space."""
    return re.sub(r"[\W_]+", " ", name.casefold().replace("&", " and ")).strip()


def sort_key(record: dict) -> tuple[str, str]:
    return normalise(record["name"]), record["candidate_id"]


def _row_problem(name: str, source: str, wikidata: str) -> str | None:
    if not name:
        return "missing name"
    if not source:
        return "missing source"
    if wikidata and not _WIKIDATA_ID.match(wikidata):
        return "bad wikidata id"
    return None


def parse_csv(text: str) -> list[Row]:
    """The rows of a catalog CSV; the first bad row raises `CatalogError("row <k>: <reason>")`."""
    reader = csv.reader(io.StringIO(text))
    if next(reader, None) != CSV_HEADER:
        raise CatalogError("bad header")
    rows = []
    for k, cells in enumerate((c for c in reader if c), start=1):  # blank lines are not rows
        name, description, source, url, wikidata = (c.replace("\x00", "").strip() for c in (cells + [""] * 5)[:5])  # Postgres refuses NUL
        if problem := _row_problem(name, source, wikidata):
            raise CatalogError(f"row {k}: {problem}")
        rows.append(Row(name, source, url, description, wikidata or None))
    return rows


def seed_rows() -> list[Row]:
    """The rows of the bundled seed file `data/catalog_seed.csv`."""
    return parse_csv((files("arp.domains.rd_lab") / "data" / "catalog_seed.csv").read_text(encoding="utf-8"))


def taxonomy_rows(taxonomies: list[Taxonomy]) -> list[Row]:
    return [Row(t.name, "arp-taxonomy", description=t.theme.description, taxonomy_id=t.taxonomy_id) for t in taxonomies]


def radar_rows(radar: dict) -> list[Row]:
    """One row per theme of `build_radar(...)`."""
    return [Row(theme["label"], "arp-radar") for theme in radar["themes"]]


class Catalog:
    """The candidates in memory with the indexes matching needs. `applied` holds, per candidate id, the rows that
    changed it, to be replayed on the stored record; `created` holds the blank records of the new candidates."""

    def __init__(self, records: dict[str, dict]) -> None:
        self.records = records
        self.applied: dict[str, list[Row]] = {}
        self.created: dict[str, dict] = {}
        self._by_wikidata = {r["wikidata_id"]: cid for cid, r in records.items() if r["wikidata_id"]}
        self._by_name: dict[str, list[str]] = {}
        for record in sorted(records.values(), key=sort_key):
            self._by_name.setdefault(normalise(record["name"]), []).append(record["candidate_id"])

    def add(self, row: Row) -> bool:
        """Applies one row; True when it made a new candidate."""
        existing = self._find(row)
        self._merge_row(existing or self._create(row), row)
        return existing is None

    def _find(self, row: Row) -> dict | None:
        """The candidate a row belongs to (a merged one hands it on to its `merged_into`), or None."""
        cid = self._by_wikidata.get(row.wikidata_id) if row.wikidata_id else None
        if cid is None:
            cid = next((c for c in self._by_name.get(normalise(row.name), []) if self._same_theme(c, row)), None)
        while cid and self.records[cid]["status"] == MERGED:
            cid = self.records[cid]["merged_into"]
        return self.records[cid] if cid else None

    def _same_theme(self, cid: str, row: Row) -> bool:
        """Same normalised name; two different Wikidata ids mean two themes."""
        theirs = self.records[cid]["wikidata_id"]
        return not (row.wikidata_id and theirs and theirs != row.wikidata_id)

    def _create(self, row: Row) -> dict:
        record = {
            "candidate_id": new_id("tc"), "name": row.name, "description": row.description, "wikidata_id": None,
            "sources": [], "status": CANDIDATE, "taxonomy_id": None, "merged_into": None, "error": None,
            "created_at": now_iso(),
        }
        self.records[record["candidate_id"]] = record
        self.created[record["candidate_id"]] = copy.deepcopy(record)
        insort(self._by_name.setdefault(normalise(row.name), []), record["candidate_id"])
        return record

    def _merge_row(self, record: dict, row: Row) -> None:
        if apply_row(record, row):
            self.applied.setdefault(record["candidate_id"], []).append(row)
        if row.wikidata_id and record["wikidata_id"] == row.wikidata_id:
            self._by_wikidata.setdefault(row.wikidata_id, record["candidate_id"])


def apply_row(record: dict, row: Row) -> bool:
    """Adds what `row` knows to `record`; True when that changed it."""
    before = copy.deepcopy(record)
    pair = {"source": row.source, "url": row.url}
    if pair not in record["sources"]:
        record["sources"].append(pair)
    if row.wikidata_id and not record["wikidata_id"]:
        record["wikidata_id"] = row.wikidata_id
    if row.taxonomy_id and record["status"] in (CANDIDATE, FAILED):
        record.update(status=DRAFTED, taxonomy_id=row.taxonomy_id, error=None)
    return record != before


def load_records(dsn: str) -> dict[str, dict]:
    return dict(JsonDocumentRepo(dsn, NAMESPACE).list_items())


def import_rows(dsn: str, rows: list[Row]) -> ImportResult:
    """Matches every row against the catalog in memory, then replays the rows that changed a candidate on its stored
    record, one `update` each, so a write that happened since the read (a draft) is kept."""
    repo = JsonDocumentRepo(dsn, NAMESPACE)
    catalog = Catalog(dict(repo.list_items()))
    new = sum(catalog.add(row) for row in rows)
    for cid, changing_rows in sorted(catalog.applied.items()):
        repo.update(cid, lambda stored, cid=cid, rows=changing_rows: _replay(stored or catalog.created[cid], rows))
    return ImportResult(new=new, added=len(rows) - new)


def _replay(stored: dict, rows: list[Row]) -> dict:
    """A changed copy of `stored`: `update` shallow-copies it, so changing it in place would hide the change from SQLAlchemy."""
    record = copy.deepcopy(stored)
    for row in rows:
        apply_row(record, row)
    return record


def list_lines(records: dict[str, dict], status: str | None = None) -> list[str]:
    """One line per candidate in list order, then the count."""
    shown = sorted((r for r in records.values() if status in (None, r["status"])), key=sort_key)
    lines = [
        f"{r['candidate_id']}  {r['status']}  {r['name']}  ({len(r['sources'])} sources)"
        + (f"  -> {r['taxonomy_id']}" if r["taxonomy_id"] else "")
        for r in shown
    ]
    return [*lines, f"{len(shown)} candidates"]


class SectorGaps(NamedTuple):
    uncovered: dict[str, list[str]]  # sector -> its NACE 2 codes, sorted by sector
    covered: int
    total: int


def sector_gaps(taxonomies: list[Taxonomy]) -> SectorGaps:
    """A sector is covered when an activity of a taxonomy's latest version names it in `core_sectors`, ignoring the
    trailing " (NN)" the table adds to some names (`core_sectors` hold the suffix-free name). `taxonomies` holds the
    latest version of each taxonomy."""
    named = {sector_name(s) for t in taxonomies for a in t.theme.activities for s in a.core_sectors}
    sectors = exiobase_sector_codes()
    uncovered = {s: sectors[s] for s in sorted(sectors) if sector_name(s) not in named}
    return SectorGaps(uncovered, len(sectors) - len(uncovered), len(sectors))
