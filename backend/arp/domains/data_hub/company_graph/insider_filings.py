"""Reads who is a director or officer from SEC's quarterly data set of Forms 3, 4 and 5
(https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets).

The files also hold addresses and every share deal. This module opens only the two tables it needs and takes only the columns named
here, so nothing else reaches the database."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Collection, Iterator
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

# Funds and firms also report as "director" when they send one to the board; they are not people.
_FIRM = re.compile(
    r"\b(l\.?\s?l\.?\s?c|l\.?\s?p|l\.?l\.?p|inc|corp|corporation|ltd|limited|company|plc|gmbh|n\.?v|s\.?a\.?|scsp|s\.?a\.? ?r\.?l|"
    r"funds?|partners|partnership|trust|holdings?|group|capital|management|investments?|investors|advis[eo]rs?|associates|foundation|bank|"
    r"ventures?|sponsor|gp)\b|\bco\.", re.I)
_NO_TITLE = re.compile(r"^see .*(remark|below|footnote)", re.I)


class Filing(NamedTuple):
    """One person in one filing for one issuer."""

    sec_number: str
    name: str
    issuer_cik: str
    roles: tuple[tuple[str, str], ...]  # (role, title)
    on: date
    left: bool  # the filer ticked "no longer subject to Section 16"
    url: str


def _rows(archive: ZipFile, table: str, columns: tuple[str, ...]) -> Iterator[dict[str, str]]:
    """The named columns of one table; every other column is dropped here."""
    with archive.open(table) as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, "utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE):
            yield {c: (row[c] or "").strip() for c in columns}


def _day(value: str) -> date:
    return datetime.strptime(value, "%d-%b-%Y").date()


def _roles(relationship: str, title: str) -> tuple[tuple[str, str], ...]:
    kinds = {k.strip() for k in relationship.split(",")}
    roles = [("director", "")] if "Director" in kinds else []
    if "Officer" in kinds:
        roles.append(("officer", "" if _NO_TITLE.match(title) else title))
    return tuple(roles)


class InsiderFilings(NamedTuple):
    people: list[Filing]
    firms: list[str]  # names left out as a fund or firm; a person called "Bank" is among them, so the load prints the names


def read_insider_zip(path: Path, issuer_ciks: Collection[str]) -> InsiderFilings:
    """Everybody who filed as director or officer of one of `issuer_ciks` (10 digits). Ten percent owners are left out."""
    with ZipFile(path) as archive:
        submissions = {
            s["ACCESSION_NUMBER"]: s
            for s in _rows(archive, "SUBMISSION.tsv",
                           ("ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "NOT_SUBJECT_SEC16", "ISSUERCIK"))
            if s["ISSUERCIK"].zfill(10) in issuer_ciks}
        owners: dict[str, list[dict[str, str]]] = {}
        for o in _rows(archive, "REPORTINGOWNER.tsv",
                       ("ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE")):
            if o["ACCESSION_NUMBER"] in submissions:
                owners.setdefault(o["ACCESSION_NUMBER"], []).append(o)
    filings = [filing for accession, group in owners.items() for filing in _filings(submissions[accession], group)]
    return InsiderFilings([f for f in filings if not _FIRM.search(f.name)], sorted({f.name for f in filings if _FIRM.search(f.name)}))


def _filings(submission: dict[str, str], owners: list[dict[str, str]]) -> Iterator[Filing]:
    filed = _day(submission["FILING_DATE"])
    on = min(filed, _day(submission["PERIOD_OF_REPORT"] or submission["FILING_DATE"]))  # a typo can put the period after the filing
    left = submission["NOT_SUBJECT_SEC16"] in ("1", "true") and len(owners) == 1  # with several filers nothing says who left
    accession, issuer = submission["ACCESSION_NUMBER"], submission["ISSUERCIK"].zfill(10)
    url = f"https://www.sec.gov/Archives/edgar/data/{int(issuer)}/{accession.replace('-', '')}/{accession}-index.htm"
    for o in owners:
        roles = _roles(o["RPTOWNER_RELATIONSHIP"], o["RPTOWNER_TITLE"])
        if roles:
            yield Filing(o["RPTOWNERCIK"].zfill(10), o["RPTOWNERNAME"], issuer, roles, on, left, url)
