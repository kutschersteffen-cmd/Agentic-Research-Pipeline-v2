"""Provider benchmarks (spec provider-benchmark): upload a provider's values, map them to a schema, start Argus runs
over the same companies, compare. This router is the only code that touches both a benchmark and an Argus flow."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_flow_store, settings_dep
from arp.argus.flows import ArgusFlow, BenchmarkOrigin, FlowStore, SchemaChoice
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import universe_id
from arp.db.fields import SchemaRegistry, normalise_metric_code
from arp.db.providers import ensure_source, ingest_rows, record_load
from arp.db.session import require_dsn, transaction
from arp.provider_benchmark.compare import NOT_CLASSIFIABLE, ComparisonRow, FieldResult, comparison_csv
from arp.provider_benchmark.files import BenchmarkError, ParsedFile, parse_file
from arp.provider_benchmark.mapping import merge_rows
from arp.provider_benchmark.reads import match_issuers, read_comparison, unregistered_codes
from arp.provider_benchmark.store import (
    Benchmark,
    BenchmarkOut,
    BenchmarkStore,
    ClassMark,
    ErrorClass,
    MatchedIssuer,
    Stage,
    UnmatchedIssuer,
    Upload,
    UploadMetric,
    class_key,
)
from arp.schemas.common import CompanyRef

router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])
analyst = Depends(require_role("analyst"))

PROVIDERS = {"msci": "MSCI", "iss": "ISS", "tpi": "TPI"}
TEMPLATE_HEADER = "isin,cik,lei,name,period_end,metric_code,metric_name,unit,value\n"
NO_UPLOAD = "Upload the provider's data first."
NO_SCHEMA = "Pick a schema first."
NOT_FOUND = "Benchmark not found"


def store_dep(settings: Settings = Depends(settings_dep)) -> BenchmarkStore:
    return BenchmarkStore(require_dsn(settings))


class RunEntry(BaseModel):
    flow_id: str
    run_id: str | None
    reporting_year: int | None
    schema_id: str | None
    schema_version: int | None
    profile: str | None
    status: str | None
    step: int
    created_at: str | None


class BenchmarkView(BenchmarkOut):
    runs: list[RunEntry]


class ListEntry(BaseModel):
    benchmark_id: str
    name: str
    provider: str | None = Field(description="The provider's display name (MSCI, ISS, TPI or the name given for Other), not the form value GET /{id} returns.")
    companies: int
    runs: int
    updated_at: str


class BenchmarkList(BaseModel):
    benchmarks: list[ListEntry]


class Comparison(BaseModel):
    run: RunEntry
    period_end: str
    fields: list[FieldResult]
    rows: list[ComparisonRow]


class NewBenchmark(BaseModel):
    name: str


class BenchmarkPatch(BaseModel):
    name: str | None = None
    schema_id: str | None = None
    draft_id: str | None = None
    pass_agreement: float | None = None
    pass_coverage: float | None = None


class MappingIn(BaseModel):
    provider_code: str
    field_id: str | None
    tolerance_pct: float
    scale: float
    confirmed: bool


class MappingPut(BaseModel):
    rows: list[MappingIn]


class RunRequest(BaseModel):
    reporting_year: int


class ClassPut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    run_id: str
    company_id: str
    provider_code: str
    period_end: date
    error_class: ErrorClass | None = Field(alias="class")
    stage: Stage | None = None


class FlowId(BaseModel):
    flow_id: str


def _get(store: BenchmarkStore, benchmark_id: str) -> Benchmark:
    bm = store.get(benchmark_id)
    if bm is None:
        raise HTTPException(404, NOT_FOUND)
    return bm


def _schema(settings: Settings, schema_id: str):
    return SchemaRegistry(require_dsn(settings)).get(schema_id)  # the newest version; KeyError when not registered


def _live_flows(bm: Benchmark, flows: FlowStore) -> list[ArgusFlow]:
    """The benchmark's flows, oldest first; a flow deleted or discarded in Argus is skipped."""
    return [f for f in (flows.get(fid) for fid in bm.flow_ids) if f is not None]


def _runs(bm: Benchmark, flows: FlowStore, settings: Settings) -> list[RunEntry]:
    """The benchmark's flows, each with its run once Argus has started it."""
    found = _live_flows(bm, flows)
    run_ids = [f.run_id for f in found if f.run_id]
    with transaction(require_dsn(settings)) as session:
        runs = {r.run_id: (r.status, r.created_at) for r in session.execute(
            select(m.Run.run_id, m.Run.status, m.Run.created_at).where(m.Run.run_id.in_(run_ids)))}
    entries = []
    for f in found:
        status, started = runs.get(f.run_id, (None, None))
        choice = f.schema_choice
        entries.append(RunEntry(
            flow_id=f.flow_id, run_id=f.run_id if started else None, reporting_year=f.reporting_year,
            schema_id=choice.schema_id if choice else None, schema_version=choice.version if choice else None,
            profile=f.settings.profile, status=str(status) if status else None, step=f.step,
            created_at=started.isoformat() if started else None,
        ))
    return entries


def _view(bm: Benchmark, flows: FlowStore | None = None, settings: Settings | None = None) -> BenchmarkView:
    """The benchmark as the API shows it; without `flows` (a new benchmark) it has no runs."""
    runs = _runs(bm, flows, settings) if flows is not None else []
    return BenchmarkView(**bm.model_dump(include=set(BenchmarkOut.model_fields)), runs=runs)


@router.post("", status_code=201)
def create_benchmark(
    req: NewBenchmark, principal: Principal = Depends(require_role("analyst")), store: BenchmarkStore = Depends(store_dep),
) -> BenchmarkView:
    name = req.name.strip()
    if not name:
        raise HTTPException(422, "Give the benchmark a name.")
    return _view(store.create(name, principal))


@router.get("", dependencies=[Depends(current_user)])
def list_benchmarks(store: BenchmarkStore = Depends(store_dep), flows: FlowStore = Depends(get_flow_store)) -> BenchmarkList:
    return BenchmarkList(benchmarks=[
        ListEntry(
            benchmark_id=b.benchmark_id, name=b.name, provider=b.provider_name, companies=b.upload.matched if b.upload else 0,
            runs=len(_live_flows(b, flows)), updated_at=b.updated_at,
        )
        for b in store.list()
    ])


@router.get("/template.csv", dependencies=[Depends(current_user)])
def template() -> Response:
    return Response(TEMPLATE_HEADER, media_type="text/csv")


@router.get("/{benchmark_id}", dependencies=[Depends(current_user)])
def get_benchmark(
    benchmark_id: str, store: BenchmarkStore = Depends(store_dep), flows: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep),
) -> BenchmarkView:
    bm = _get(store, benchmark_id)
    return _view(bm, flows, settings)


@router.delete("/{benchmark_id}", status_code=204, dependencies=[analyst])
def delete_benchmark(benchmark_id: str, store: BenchmarkStore = Depends(store_dep)) -> None:
    """Removes the document only; the provider values, the load and the Argus flows stay."""
    if not store.delete(benchmark_id):
        raise HTTPException(404, NOT_FOUND)


def _schema_fields(settings: Settings, schema_id: str | None) -> list[tuple[str, str]]:
    return [(f.field_id, f.name) for f in _schema(settings, schema_id).fields] if schema_id else []


@router.patch("/{benchmark_id}", dependencies=[analyst])
def patch_benchmark(
    benchmark_id: str, req: BenchmarkPatch, store: BenchmarkStore = Depends(store_dep),
    flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> BenchmarkView:
    bm = _get(store, benchmark_id)
    if req.name is not None and not req.name.strip():
        raise HTTPException(422, "Give the benchmark a name.")
    if any(t is not None and not 0 <= t <= 1 for t in (req.pass_agreement, req.pass_coverage)):
        raise HTTPException(422, "Thresholds are between 0 and 1.")
    fields: list[tuple[str, str]] = []
    if req.schema_id is not None:
        if bm.upload is None:
            raise HTTPException(409, NO_UPLOAD)
        try:
            fields = _schema_fields(settings, req.schema_id)
        except KeyError:
            raise HTTPException(422, f"Schema {req.schema_id} is not registered.") from None

    def change(b: Benchmark) -> None:
        if req.name is not None:
            b.name = req.name.strip()
        if req.draft_id is not None:
            b.draft_id = req.draft_id
        if req.pass_agreement is not None:
            b.pass_agreement = req.pass_agreement
        if req.pass_coverage is not None:
            b.pass_coverage = req.pass_coverage
        if req.schema_id is not None and req.schema_id != b.schema_id:
            b.schema_id = req.schema_id
            b.mapping = merge_rows([], [(x.code, x.name, x.data_type) for x in b.upload.metrics], fields)

    updated = store.update(benchmark_id, change)
    return _view(updated, flows, settings)


def _read_upload(file: UploadFile, provider: str, provider_name: str | None, form_period: str | None, settings: Settings):
    """The file's bytes and parse, after every check that needs no database."""
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise BenchmarkError(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    if not (file.filename or "").lower().endswith((".csv", ".xlsx")):
        raise BenchmarkError(415, "Upload a CSV or XLSX file.")
    if provider not in (*PROVIDERS, "other"):
        raise BenchmarkError(422, "Pick MSCI, ISS, TPI or Other.")
    if provider == "other" and not normalise_metric_code(provider_name or ""):
        raise BenchmarkError(422, "Give the provider's name.")
    period = None
    if form_period and form_period.strip():
        try:
            period = date.fromisoformat(form_period.strip())
        except ValueError:
            raise BenchmarkError(422, f"{form_period} is not a date (use YYYY-MM-DD).") from None
    return data, parse_file(data, file.filename, period)


def _ingest(parsed: ParsedFile, data: bytes, bm: Benchmark, provider: str, provider_name: str | None, file_name: str, dsn: str):
    """Loads the provider's values; returns the source slug, the load id, whether the file was already loaded, the
    register company of each issuer and the codes the loader left out."""
    display = PROVIDERS.get(provider) or (provider_name or "").strip()
    slug = provider if provider in PROVIDERS else f"bench_{normalise_metric_code(display)}"
    with transaction(dsn) as session:
        source_id = ensure_source(session, slug, name=display, kind="file", licence=m.Licence.INTERNAL_ONLY, id_scheme=None)
        load = record_load(
            session, source_id, data, request={"benchmark_id": bm.benchmark_id, "file_name": file_name}, as_of=parsed.period_ends[-1])
        if not load.unchanged:
            ingest_rows(session, load.load_id, parsed.rows)
        companies = match_issuers(session, parsed.issuers)
        left_out = unregistered_codes(session, source_id, [x.code for x in parsed.metrics])
    return slug, display, load, companies, left_out


@router.post("/{benchmark_id}/source", dependencies=[analyst])
def upload_source(
    benchmark_id: str, file: UploadFile, provider: Annotated[str, Form()], provider_name: Annotated[str | None, Form()] = None,
    period_end: Annotated[str | None, Form()] = None, store: BenchmarkStore = Depends(store_dep),
    flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> BenchmarkView:
    bm = _get(store, benchmark_id)
    try:
        data, parsed = _read_upload(file, provider, provider_name, period_end, settings)
    except BenchmarkError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
    slug, display, load, companies, left_out = _ingest(parsed, data, bm, provider, provider_name, file.filename, require_dsn(settings))
    metrics = [UploadMetric(code=x.code, name=x.name, data_type=x.data_type) for x in parsed.metrics if x.code not in left_out]
    matched = [
        MatchedIssuer(isin=i.isin, cik=i.cik, lei=i.lei, name=i.name, company_id=str(c))
        for i, c in zip(parsed.issuers, companies, strict=True) if c
    ]
    unmatched = [UnmatchedIssuer(isin=i.isin, cik=i.cik, lei=i.lei, name=i.name) for i, c in zip(parsed.issuers, companies, strict=True) if not c]
    fields = _schema_fields(settings, bm.schema_id)

    def change(b: Benchmark) -> None:
        b.provider, b.provider_name, b.source_slug, b.load_id = provider, display, slug, load.load_id
        b.upload = Upload(
            file_name=file.filename, rows=parsed.data_rows, metrics=metrics, issuers=len(parsed.issuers), matched=len(matched),
            unmatched=unmatched, blank_values=parsed.blank_values, collisions=left_out, unchanged=load.unchanged,
        )
        b.matched = matched
        b.period_ends = [d.isoformat() for d in parsed.period_ends]
        b.mapping = merge_rows(b.mapping, [(x.code, x.name, x.data_type) for x in metrics], fields) if b.schema_id else []

    updated = store.update(benchmark_id, change)
    return _view(updated, flows, settings)


@router.put("/{benchmark_id}/mapping", dependencies=[analyst])
def put_mapping(
    benchmark_id: str, req: MappingPut, store: BenchmarkStore = Depends(store_dep),
    flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> BenchmarkView:
    bm = _get(store, benchmark_id)
    if bm.schema_id is None:
        raise HTTPException(409, NO_SCHEMA)
    names = dict(_schema_fields(settings, bm.schema_id))
    codes = {x.code for x in bm.upload.metrics}
    for row in req.rows:
        if row.provider_code not in codes:
            raise HTTPException(422, f"{row.provider_code} is not in the provider's file.")
        if row.field_id is not None and row.field_id not in names:
            raise HTTPException(422, f"{row.field_id} is not a field of {bm.schema_id}.")
        if not 0 <= row.tolerance_pct <= 100:
            raise HTTPException(422, "Tolerance must be between 0 and 100 %.")
        if row.scale <= 0:
            raise HTTPException(422, "Scale must be above 0.")
    given = {r.provider_code: r for r in req.rows}

    def change(b: Benchmark) -> None:
        b.mapping = [
            r.model_copy(update={
                "field_id": g.field_id, "field_name": names.get(g.field_id), "tolerance_pct": g.tolerance_pct,
                "scale": g.scale, "confirmed": g.confirmed,
            }) if (g := given.get(r.provider_code)) else r
            for r in b.mapping
        ]

    updated = store.update(benchmark_id, change)
    return _view(updated, flows, settings)


def _company_refs(bm: Benchmark, dsn: str) -> list[CompanyRef]:
    """The matched companies in the file's order, each once (a company under two ISINs, such as share classes, has the
    first one's identifiers), as an Argus flow holds them (no identity run is started)."""
    first = {i.company_id: i for i in reversed(bm.matched)}  # the earliest issuer of a company wins
    with transaction(dsn) as session:
        refs = []
        for i in (first[c] for c in dict.fromkeys(i.company_id for i in bm.matched)):
            company = UUID(i.company_id)
            refs.append(CompanyRef(
                company_id=universe_id(session, company) or i.company_id, entity_id=company, name=session.get(m.Company, company).name,
                isin=i.isin, cik=i.cik, lei=i.lei,
            ))
        return refs


@router.post("/{benchmark_id}/runs", status_code=201)
def open_in_argus(
    benchmark_id: str, req: RunRequest, principal: Principal = Depends(require_role("analyst")),
    store: BenchmarkStore = Depends(store_dep), flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> FlowId:
    """One Argus flow for a reporting year, at step 2, holding the file's companies and the schema's newest version."""
    bm = _get(store, benchmark_id)
    if bm.upload is None:
        raise HTTPException(409, NO_UPLOAD)
    if bm.schema_id is None:
        raise HTTPException(409, NO_SCHEMA)
    if not bm.matched:
        raise HTTPException(409, "No company of the file is in the company register.")
    if not 2000 <= req.reporting_year <= 2100:
        raise HTTPException(422, "Pick a reporting year.")
    companies = _company_refs(bm, require_dsn(settings))
    choice = SchemaChoice(schema_id=bm.schema_id, version=_schema(settings, bm.schema_id).version)

    def start(f: ArgusFlow) -> None:
        f.started_from, f.companies, f.reporting_year, f.schema_choice, f.step = "Benchmark", companies, req.reporting_year, choice, 2
        f.benchmark = BenchmarkOrigin(benchmark_id=bm.benchmark_id, name=bm.name)

    flow = flows.update(flows.create(principal).flow_id, start)
    store.update(benchmark_id, lambda b: b.flow_ids.append(flow.flow_id))
    return FlowId(flow_id=flow.flow_id)


def _compare(
    bm: Benchmark, run_id: str | None, period_end: date | None, flows: FlowStore, settings: Settings
) -> Comparison:
    runs = _runs(bm, flows, settings)
    started = [r for r in runs if r.run_id]
    if not started:
        raise HTTPException(409, "Run the benchmark first.")
    if run_id is None:
        run = started[-1]
    else:
        run = next((r for r in started if r.run_id == run_id), None)
        if run is None:
            raise HTTPException(404, "Run not found")
    if period_end is None:
        dates = [date.fromisoformat(p) for p in bm.period_ends]
        period_end = next((d for d in reversed(dates) if d.year == run.reporting_year), dates[-1] if dates else None)
    types = {f.field_id: str(f.data_type) for f in _schema(settings, bm.schema_id).fields} if bm.schema_id else {}
    with transaction(require_dsn(settings)) as session:
        fields, rows = read_comparison(session, bm, run.run_id, run.reporting_year, period_end, types)
    return Comparison(run=run, period_end=period_end.isoformat(), fields=fields, rows=rows)


@router.get("/{benchmark_id}/comparison", dependencies=[Depends(current_user)])
def comparison(
    benchmark_id: str, run_id: Annotated[str | None, Query()] = None, period_end: Annotated[date | None, Query()] = None,
    store: BenchmarkStore = Depends(store_dep), flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> Comparison:
    return _compare(_get(store, benchmark_id), run_id, period_end, flows, settings)


@router.get("/{benchmark_id}/comparison.csv", dependencies=[Depends(current_user)])
def comparison_file(
    benchmark_id: str, run_id: Annotated[str | None, Query()] = None, period_end: Annotated[date | None, Query()] = None,
    store: BenchmarkStore = Depends(store_dep), flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> Response:
    found = _compare(_get(store, benchmark_id), run_id, period_end, flows, settings)
    headers = {"Content-Disposition": f'attachment; filename="benchmark-{benchmark_id}-{found.period_end}.csv"'}
    return Response(comparison_csv(found.rows, found.period_end), media_type="text/csv", headers=headers)


@router.put("/{benchmark_id}/classes", dependencies=[analyst])
def put_class(
    benchmark_id: str, req: ClassPut, store: BenchmarkStore = Depends(store_dep),
    flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
) -> BenchmarkView:
    """Records why a difference exists. A class never changes an observation, a review item or a company fact."""
    if req.stage and req.error_class != "arp_wrong":
        raise HTTPException(422, "A stage goes only with ARP wrong.")
    bm = _get(store, benchmark_id)
    found = _compare(bm, req.run_id, req.period_end, flows, settings)
    row = next((r for r in found.rows if r.company_id == req.company_id and r.provider_code == req.provider_code), None)
    if row is None:
        raise HTTPException(404, "Row not found")
    if req.error_class is not None and row.outcome in NOT_CLASSIFIABLE:
        raise HTTPException(422, "Only a difference can be classified.")
    key = class_key(found.run.run_id, req.company_id, req.provider_code, found.period_end)

    def change(b: Benchmark) -> None:
        if req.error_class is None:
            b.classes.pop(key, None)
        else:
            b.classes[key] = ClassMark(error_class=req.error_class, stage=req.stage)

    updated = store.update(benchmark_id, change)
    return _view(updated, flows, settings)
