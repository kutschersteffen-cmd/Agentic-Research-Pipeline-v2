"""Reads a provider's file (CSV or XLSX, long or wide) into provider rows (spec provider-benchmark, decision 4)."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from arp.db.fields import normalise_metric_code
from arp.db.models import IdScheme
from arp.db.providers import ProviderRow

MAX_METRICS = 500
_NO_VALUE = {"", "na", "n/a", "-"}
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
_ID_COLUMNS = {"isin": IdScheme.ISIN, "cik": IdScheme.CIK, "lei": IdScheme.LEI}
_NOT_METRICS = {*_ID_COLUMNS, "name", "period_end", "fiscal_year"}


class BenchmarkError(Exception):
    """A request the benchmark refuses: an HTTP status and the exact detail text the API sends."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


@dataclass
class Issuer:
    """One company of the file as the file names it."""

    isin: str | None
    cik: str | None
    lei: str | None
    name: str | None

    def ids(self) -> list[tuple[IdScheme, str]]:
        return [(s, v) for s, v in ((IdScheme.ISIN, self.isin), (IdScheme.CIK, self.cik), (IdScheme.LEI, self.lei)) if v]


@dataclass
class Metric:
    code: str
    name: str
    data_type: str  # "number" or "string"
    unit: str | None


@dataclass
class ParsedFile:
    rows: list[ProviderRow]
    data_rows: int  # lines under the header
    metrics: list[Metric]
    issuers: list[Issuer]  # in file order, each once
    blank_values: int
    period_ends: list[date] = field(default_factory=list)  # ascending, each once


def _cells(data: bytes, file_name: str) -> tuple[list[str], list[tuple[int, list]], bool]:
    """Header, the data lines with their file row numbers (the header is row 1, blank lines count) and whether
    numbers use a decimal comma (a `;` separated CSV)."""
    if file_name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook

        from arp.core.zip_guard import check_zip

        try:
            check_zip(data)
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
            lines = [list(r) for r in sheet.iter_rows(values_only=True)]
        except Exception as exc:  # openpyxl raises a different error for each kind of bad file
            raise BenchmarkError(422, "The file could not be read.") from exc
        decimal_comma = False
    else:
        text = data.decode("utf-8-sig", errors="replace")
        header_line = text.partition("\n")[0]
        decimal_comma = header_line.count(";") > header_line.count(",")
        lines = list(csv.reader(io.StringIO(text, newline=""), delimiter=";" if decimal_comma else ","))
    numbered = [(n, r) for n, r in enumerate(lines, 1) if any(c not in (None, "") for c in r)]
    if not numbered:
        raise BenchmarkError(422, "The file has no data rows.")
    header = [str(c).strip() if c is not None else "" for c in numbered[0][1]]
    return header, numbered[1:], decimal_comma


def _text(cell) -> str:
    if cell is None:
        return ""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell).strip()


def _number(cell, decimal_comma: bool) -> float | int | None:
    if isinstance(cell, bool):
        return None
    if isinstance(cell, int | float):
        return cell
    s = re.sub(r"\s", "", str(cell))
    s = s.replace(".", "").replace(",", ".") if decimal_comma else s.replace(",", "")
    if not _NUMBER.fullmatch(s):
        return None
    n = float(s)
    return int(n) if n.is_integer() else n


def _date(cell, row_no: int) -> date:
    if isinstance(cell, datetime):
        return cell.date()
    if isinstance(cell, date):
        return cell
    text = _text(cell)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise BenchmarkError(422, f"Row {row_no}: {text} is not a date (use YYYY-MM-DD).") from None


def _period(line: dict[str, object], row_no: int, form_period: date | None) -> date:
    if _text(line.get("period_end")):
        return _date(line["period_end"], row_no)
    year = _text(line.get("fiscal_year"))
    if year:
        if not re.fullmatch(r"\d{4}", year):
            raise BenchmarkError(422, f"Row {row_no}: {year} is not a date (use YYYY-MM-DD).")
        return date(int(year), 12, 31)
    if form_period is None:
        raise BenchmarkError(422, "Give the period end or add a period_end column.")
    return form_period


@dataclass
class Point:
    """One data point of the file: a cell read for a metric on a data line."""

    index: int  # the data line, from 0
    line: dict
    code: str
    name: str
    unit: str
    cell: object


def _points(lines: list[dict[str, object]], header: list[str], long: bool) -> list[Point]:
    if long:
        return [
            Point(i, line, _text(line.get("metric_code")), _text(line.get("metric_name")) or _text(line.get("metric_code")),
                  _text(line.get("unit")), line.get("value"))
            for i, line in enumerate(lines) if _text(line.get("metric_code"))
        ]
    codes = [h for h in header if h and h.lower() not in _NOT_METRICS]
    return [Point(i, line, code, code, "", line.get(code.lower())) for i, line in enumerate(lines) for code in codes]


def _metrics(points: list[Point], decimal_comma: bool) -> dict[str, Metric]:
    """One metric per code in file order; `number` when every non-blank value of it reads as a number."""
    found: dict[str, Metric] = {}
    for p in points:
        metric = found.setdefault(p.code, Metric(p.code, p.name, "number", p.unit or None))
        if _text(p.cell).lower() not in _NO_VALUE and _number(p.cell, decimal_comma) is None:
            metric.data_type = "string"
        metric.unit = metric.unit or p.unit or None
    if len(found) > MAX_METRICS:
        raise BenchmarkError(422, f"The file has {len(found)} data points; the limit is {MAX_METRICS}.")
    seen: dict[str, str] = {}
    for code in found:
        field_code = normalise_metric_code(code)
        if field_code in seen:
            raise BenchmarkError(422, f"{seen[field_code]} and {code} become the same field; rename one.")
        if not field_code:
            raise BenchmarkError(422, f"{code} is not a usable data point name.")
        seen[field_code] = code
    return found


def parse_file(data: bytes, file_name: str, form_period: date | None) -> ParsedFile:
    header, body, decimal_comma = _cells(data, file_name)
    names = [h.lower() for h in header]
    if not any(n in _ID_COLUMNS for n in names):
        raise BenchmarkError(422, "The file needs an ISIN, CIK or LEI column.")
    if not ({"period_end", "fiscal_year"} & set(names)) and form_period is None:
        raise BenchmarkError(422, "Give the period end or add a period_end column.")
    lines = [{n: c for n, c in zip(names, row, strict=False) if n} for _, row in body]
    long = "metric_code" in names and "value" in names
    points = _points(lines, header, long)
    periods = [_period(line, row_no, form_period) for line, (row_no, _) in zip(lines, body, strict=True)]
    if not lines:
        raise BenchmarkError(422, "The file has no data rows.")
    metrics = _metrics(points, decimal_comma)

    issuers: dict[tuple, Issuer] = {}
    rows, blanks = [], 0
    for p in points:
        issuer = Issuer(*(_text(p.line.get(c)) or None for c in ("isin", "cik", "lei", "name")))
        issuers.setdefault((issuer.isin, issuer.cik, issuer.lei), issuer)
        metric = metrics[p.code]
        blank = _text(p.cell).lower() in _NO_VALUE
        blanks += blank
        value = None if blank else _number(p.cell, decimal_comma) if metric.data_type == "number" else _text(p.cell)
        rows.append(ProviderRow(
            issuer_ids=issuer.ids(), metric_code=p.code, metric_name=metric.name, unit=metric.unit,
            data_type=metric.data_type, period_end=periods[p.index], value=value,
        ))
    return ParsedFile(rows, len(lines), list(metrics.values()), list(issuers.values()), blanks, sorted(set(periods)))
