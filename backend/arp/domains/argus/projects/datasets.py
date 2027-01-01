"""Fixed versions of a project's results to hand over (spec argus-project-screens, decision 11). A version is written once
and never changes: later decisions go into the next one."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from arp.argus.flows import FlowStore
from arp.argus.ledger_grid import GridCell
from arp.config import Settings
from arp.core.csv_safe import csv_row
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.domains.argus.calculations.views import CalculationRef, InputView
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.results import Leaving, MatrixCell, ProjectTable, leaving, project_table, schema_ref_of
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.job_runtime.review_queue import item_states
from arp.schemas.datapoints import SchemaRef
from arp.schemas.review import results_field_key

NAMESPACE = "argus_datasets"
CSV_COLUMNS = ("company_id", "company", "field", "value", "unit", "status", "page", "quote", "reviewer")
ROW_COLUMNS = ("item", "basis")  # only in a file that holds a row


class DatasetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    addon_id: str | None = None
    year: int | None = None


class DatasetCounts(BaseModel):
    approved: int  # calculated values included
    not_disclosed: int
    open: int


class DatasetCalculation(CalculationRef):
    inputs: list[InputView]


class DatasetValue(BaseModel):
    company_id: str
    company: str
    field_id: str
    field: str
    value: int | float | str | bool | None
    unit: str | None
    status: str
    run_id: str | None
    item_key: str | None
    page: int | None
    quote: str | None
    reviewer: str | None
    item: str | None = Field(default=None, description="A row of a field with several rows per company: the name of its object as printed, or of its segment; null for a single value.")
    basis: str | None = Field(default=None, description="What tells the row from the field's others, as stored (`object:…`, `segment:…`); null for a single value.")
    calculation: DatasetCalculation | None = None


class DatasetInfo(BaseModel):
    version: int
    created_at: str
    created_by: str
    year: int
    schema_ref: SchemaRef
    addon_id: str | None
    counts: DatasetCounts


class Dataset(DatasetInfo):
    values: list[DatasetValue]


class DatasetList(BaseModel):
    datasets: list[DatasetInfo]


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(settings.postgres_dsn, NAMESPACE)


def _origins(run_store: RunStore, run_id: str, item_keys: set[str]) -> dict[str, dict[str, Any]]:
    """Item key -> page, quote and reviewer: the correction's own passage when a person corrected the value, else the
    first passage found in the document."""
    decided = {k: s.effective for k, s in item_states(run_store, run_id).items() if s.effective}
    origins = {}
    for record in run_store.read_results(run_id):
        for f in record.get("fields", []):
            key = results_field_key(record, f)
            if key not in item_keys:
                continue
            decision, cited = decided.get(key, {}), f.get("citations") or []
            passage = decision.get("correction_citation") or next((c for c in cited if c.get("grounded")), cited[0] if cited else {})
            origins[key] = {"page": passage.get("page"), "quote": passage.get("quote"), "reviewer": decision.get("reviewer")}
    return origins


def _item(row: GridCell) -> str:
    return row.object_name or row.basis.split(":", 1)[1]


def _values(left: Leaving, table: ProjectTable, run_store: RunStore) -> list[DatasetValue]:
    """The single values, then the rows by company, field, item and basis."""
    company_at = {rid: n for n, (rid, _, _) in enumerate(table.universe)}
    field_at = {f.field_id: n for n, f in enumerate(table.fields)}
    values = sorted(left.values, key=lambda v: (company_at[v.company_id], field_at[v.field_id]))
    rows = sorted(left.rows, key=lambda r: (company_at[r.company_id], field_at[r.field_id], _item(r), r.basis))
    companies = {rid: name for rid, name, _ in table.universe}
    fields = {f.field_id: f.name for f in table.fields}
    keys: dict[str, set[str]] = {}
    for c in [*values, *rows]:
        if c.run_id is not None:
            keys.setdefault(c.run_id, set()).add(c.item_key)
    origins = {run_id: _origins(run_store, run_id, wanted) for run_id, wanted in keys.items()}
    unknown = {"page": None, "quote": None, "reviewer": None}

    def value_of(c: MatrixCell | GridCell, **more: Any) -> DatasetValue:
        return DatasetValue(
            company_id=c.company_id, company=companies[c.company_id], field_id=c.field_id, field=fields[c.field_id], value=c.value, unit=c.unit,
            status=c.status, run_id=c.run_id, item_key=c.item_key, **more,
            **(origins[c.run_id].get(c.item_key, unknown) if c.run_id is not None else unknown))

    return [value_of(v, calculation=_calculation_of(v)) for v in values] + [value_of(r, item=_item(r), basis=r.basis) for r in rows]


def _calculation_of(c: MatrixCell) -> DatasetCalculation | None:
    """What a calculated value was made from, as the step stored it."""
    if c.calculation is None:
        return None
    return DatasetCalculation(**c.calculation.model_dump(), inputs=[InputView(**i) for i in c.calculation_inputs])


def create_dataset(project: Project, req: DatasetRequest, by: str, settings: Settings, run_store: RunStore, flows: FlowStore) -> Dataset:
    """Freezes one year of the project's settled values as its next version."""
    table = project_table(project, run_store, flows, req.addon_id)
    year = req.year or table.default_year
    left = leaving(table, year)
    if not (left.values or left.rows):
        raise Conflict("No approved value to hand over.")
    draft = Dataset(
        version=1, created_at=datetime.now(UTC).isoformat(), created_by=by, year=year, schema_ref=schema_ref_of(project, req.addon_id),
        addon_id=req.addon_id, counts=DatasetCounts(**left.counts()), values=_values(left, table, run_store))
    return _store_next(project.project_id, draft, settings)


def _store_next(project_id: str, draft: Dataset, settings: Settings) -> Dataset:
    """Writes the draft under the first free number. Two people at once: the second finds the number taken and gets the next."""
    version = max((d.version for d in list_datasets(project_id, settings).datasets), default=0) + 1
    while True:
        dataset = draft.model_copy(update={"version": version})
        if _repo(settings).put_if_absent(f"{project_id}:{version}", {"project_id": project_id, **dataset.model_dump(mode="json")}):
            return dataset
        version += 1


def list_datasets(project_id: str, settings: Settings) -> DatasetList:
    rows = _repo(settings).list_items("values", project_id=project_id)
    return DatasetList(datasets=sorted((DatasetInfo.model_validate(d) for _, d in rows), key=lambda d: -d.version))


def newest_datasets(settings: Settings) -> list[tuple[str, Dataset]]:
    """The newest version of every project, add-on and year, with the project's id."""
    newest: dict[tuple, tuple[int, str]] = {}
    for key, doc in _repo(settings).list_items("values"):
        slot = (doc["project_id"], doc["addon_id"] or "", doc["year"])
        newest[slot] = max(newest.get(slot, (0, "")), (doc["version"], key))
    documents = _repo(settings).get_many([key for _, key in newest.values()])
    return [(slot[0], Dataset.model_validate(documents[key])) for slot, (_, key) in sorted(newest.items())]


def all_datasets(settings: Settings) -> list[tuple[str, DatasetInfo]]:
    """(project id, version) of every project's datasets, without their values."""
    return [(d["project_id"], DatasetInfo.model_validate(d)) for _, d in _repo(settings).list_items("values")]


def get_dataset(project_id: str, version: int, settings: Settings) -> Dataset:
    found = _repo(settings).get(f"{project_id}:{version}")
    if found is None:
        raise NotFound(f"Dataset version {version} not found.")
    return Dataset.model_validate(found)


def dataset_csv(dataset: Dataset) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    columns = (*CSV_COLUMNS, *ROW_COLUMNS) if any(v.basis for v in dataset.values) else CSV_COLUMNS
    calculated = any(v.calculation for v in dataset.values)
    writer.writerow((*columns, "calculation") if calculated else columns)
    for v in dataset.values:
        row = [getattr(v, c) for c in columns]
        writer.writerow(csv_row([*row, f"version {v.calculation.version}" if v.calculation else ""] if calculated else row))
    return out.getvalue()
