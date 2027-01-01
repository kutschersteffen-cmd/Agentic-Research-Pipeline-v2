"""The values of a list in Review (spec theme-lab-values, slice 2): what is open, the clear values, and the copy a submitted list keeps."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterable

from pydantic import BaseModel

from arp.core.csv_safe import csv_row
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_builder import clear
from arp.domains.rd_lab.theme_builder.classification import ClassificationView, Kind, value_open
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.domains.rd_lab.theme_builder.values_decisions import NAMESPACE
from arp.domains.rd_lab.theme_builder.values_view import ThemeValuesView

KIND_NAMES: dict[Kind, str] = {
    "pure_play": "Pure play", "growing": "Growing", "investing": "Investing now", "market": "On the market", "early": "Early stage", "unknown": "Not enough values"}
CSV_HEAD = ("Company", "Activity", "Value", "Result", "Unit", "Period", "Status", "Decided by", "Note", "Quote", "Source", "Page", "Warnings")
STATUS_NAMES = {"clear": "Clear", "doubtful": "Doubtful", "not_stated": "Not stated", "error": "Not read"}


class Snapshot(BaseModel):
    """The values and the Classification as they were when the list was submitted."""

    view: ThemeValuesView
    classification: ClassificationView


class SnapshotStore:
    """The copy of a submitted list in `theme_lab_values`, under `<builder_key>:<submission>`. The workspace of the list keeps this key."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def save(self, builder_key: str, submission: str, snapshot: Snapshot) -> str:
        key = f"{builder_key}:{submission}"
        self._repo.put(key, snapshot.model_dump(mode="json"))
        return key

    def get(self, key: str | None) -> Snapshot | None:
        stored = self._repo.get(key) if key else None
        return Snapshot.model_validate(stored) if stored else None


def off_view() -> ThemeValuesView:
    """What a list shows that has no values: submitted before they existed, or never read."""
    return ThemeValuesView(state="off", reason=None, done=None, total=None, cost_usd=None, cost_limit_usd=None, missing=0, schema_version=None, fields=[], rows=[])


def read_something(view: ThemeValuesView) -> bool:
    return view.state != "off" or bool(view.rows)


def open_counts(view: ThemeValuesView) -> tuple[int, int]:
    """Doubtful values nobody decided, and clear ones nobody decided or approved."""
    waiting = [r for r in view.rows if value_open(r)]
    return sum(r.status == "doubtful" for r in waiting), sum(r.status == "clear" for r in waiting)


def company_open(rows: Iterable[CompanyRating], approvals: clear.ClearDoc, decided: Callable[[str], bool]) -> set[str]:
    """Companies whose own result waits for a person: an open decision, an unclear level, or a clear result nobody approved."""
    rows = list(rows)
    waiting = {c.company_id for g in clear.groups(rows, approvals, decided) for c in g.companies if c.approved_by is None}
    return waiting | {r.company_id for r in rows if clear.needs_person(r)}


def clear_values(view: ThemeValuesView) -> clear.ClearValuesGroup:
    """Every clear value nobody decided or approved, with its approval if it has one."""
    names = {f.field_id: f.name for f in view.fields}
    items = [
        clear.ClearValue(company_id=r.company_id, name=r.name, field_id=r.field_id, field=names.get(r.field_id, r.field_id), value=r.value, unit=r.unit,
                         warnings=r.warnings, approved_by=r.approved_by, approved_at=r.approved_at)
        for r in view.rows if r.status == "clear" and (r.decision is None or r.approved_by is not None)]
    return clear.ClearValuesGroup(items=sorted(items, key=lambda i: not i.warnings))  # a stable sort: the rows with a warning first


def values_csv(view: ThemeValuesView) -> str:
    """One line for each row, also the ones not stated."""
    fields = {f.field_id: f for f in view.fields}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_HEAD)
    for r in view.rows:
        field = fields.get(r.field_id)
        writer.writerow(csv_row([
            r.name, (field.activity if field and field.activity else "Other values"), field.name if field else r.field_id, "" if r.value is None else r.value, r.unit or "",
            r.period or "", STATUS_NAMES[r.status], r.decision.by if r.decision else "", (r.decision.note or "") if r.decision else "", r.quote or "", r.title or "",
            "" if r.page is None else r.page, " ".join(r.warnings)]))
    return buffer.getvalue()
