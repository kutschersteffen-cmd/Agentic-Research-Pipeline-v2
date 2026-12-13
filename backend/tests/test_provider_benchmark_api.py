"""Provider benchmark API (spec provider-benchmark, slice 1): upload, mapping, Argus flows, comparison, classes."""

import io
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.main import app
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.fields import SchemaRegistry
from arp.db.observations import CitationIn, ObservationIn, record
from arp.db.session import transaction
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

ANALYST = Principal(user_id="ann", name="Ann", role="analyst")
F1 = (
    "isin,cik,name,period_end,metric_code,metric_name,unit,value\n"
    "US0000000001,,Alpha Corp,2024-12-31,SCOPE1,Scope 1 emissions,t,1200\n"
    "US0000000001,,Alpha Corp,2024-12-31,NET_ZERO,Net zero target,,Yes\n"
    ',0000000002,Beta Inc,2024-12-31,SCOPE1,Scope 1 emissions,t,"1,000.5"\n'
    "US9999999999,,Unknown Co,2024-12-31,SCOPE1,Scope 1 emissions,t,5\n"
)
COMPANIES = {  # key -> (name, scheme, identifier)
    "C1": ("Alpha Corp", "ISIN", "US0000000001"), "C2": ("Beta Inc", "CIK", "0000000002"),
    "C3": ("Gamma AG", "ISIN", "US0000000003"), "C4": ("Delta plc", "ISIN", "US0000000004"),
    "C5": ("Epsilon SA", "ISIN", "US0000000005"), "C6": ("Zeta NV", "ISIN", "US0000000006"),
    "C7": ("Eta Oy", "ISIN", "US0000000007"), "C8": ("Theta Ltd", "ISIN", "US0000000008"),
}


def _field(field_id: str, name: str, data_type: FieldDataType) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=name, description=name, data_type=data_type, extraction_instructions="Find it.")


class World:
    def __init__(self, http: TestClient, settings: Settings) -> None:
        self.http, self.settings, self.dsn = http, settings, settings.postgres_dsn
        with transaction(self.dsn) as s:
            self.ids = {k: resolve(s, [(sch, v)], name=name, allow_create=True).company_id for k, (name, sch, v) in COMPANIES.items()}
        registry = SchemaRegistry(self.dsn)
        for schema_id, fields in {
            "S": [("scope1_emissions", "Scope 1 emissions", FieldDataType.NUMBER), ("net_zero_target", "Net zero target", FieldDataType.BOOLEAN),
                  ("climate_policy", "Climate policy", FieldDataType.STRING)],
            "T": [("ghg_scope_1", "GHG scope 1 total", FieldDataType.NUMBER), ("board_size", "Board size", FieldDataType.NUMBER)],
            "U": [("scope_east", "Scope 1 east", FieldDataType.NUMBER), ("scope_west", "Scope 1 west", FieldDataType.NUMBER),
                  ("climate_policy", "Climate policy", FieldDataType.STRING)],
        }.items():
            registry.save(DataPointSchema(schema_id=schema_id, name=schema_id, fields=[_field(*f) for f in fields]))

    def create(self, name="MSCI pilot") -> str:
        return self.http.post("/api/benchmarks", json={"name": name}).json()["benchmark_id"]

    def upload(self, bid: str, csv: str = F1, *, provider="msci", file_name="f.csv", **form):
        return self.http.post(f"/api/benchmarks/{bid}/source", data={"provider": provider, **form},
                              files={"file": (file_name, io.BytesIO(csv.encode()), "text/csv")})

    def ready(self, csv: str = F1, schema="S") -> str:
        """A benchmark with the file uploaded and the schema picked."""
        bid = self.create()
        assert self.upload(bid, csv).status_code == 200
        assert self.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": schema}).status_code == 200
        return bid

    def confirm(self, bid: str, *rows: tuple[str, str, float, float]) -> None:
        body = {"rows": [{"provider_code": c, "field_id": f, "tolerance_pct": t, "scale": s, "confirmed": True} for c, f, t, s in rows]}
        assert self.http.put(f"/api/benchmarks/{bid}/mapping", json=body).status_code == 200

    def run(self, bid: str, run_id: str, year=2024, profile=None) -> str:
        """An Argus flow of the benchmark, started as `run_id`, with a runs row."""
        flow_id = self.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": year}).json()["flow_id"]

        def start(f):
            f.run_id = run_id
            f.settings.profile = profile

        FlowStore(self.dsn, self.settings.runs_dir / "_flows").update(flow_id, start)
        with transaction(self.dsn) as s:
            s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.COMPLETED, created_at=datetime(2026, 12, 1, tzinfo=UTC)))
        return flow_id

    def arp(self, run_id: str, company: str, field_id: str, value, state="found", period=date(2024, 12, 31), canonical="same", **cite):
        """An ARP observation of a run; `cite` (page, quote) adds a primary citation and a review item."""
        canon = value if canonical == "same" else canonical
        with transaction(self.dsn) as s:
            if cite and s.get(m.Document, "D") is None:
                s.add(m.Document(doc_id="D", company_id=self.ids[company], doc_type="10-K", title="D", content_key="k"))
                s.flush()
            obs = ObservationIn(
                company_id=self.ids[company], field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, run_id=run_id,
                period_end=period, value=value, value_state=m.ValueState(state), unit="t", canonical_value=canon, route=m.Route.REVIEW,
                citations=[CitationIn(doc_id="D", page=cite["page"], quote=cite["quote"])] if cite else [],
            )
            (obs_id,) = record(s, [obs], apply_facts=False)
            if cite:
                item = m.ReviewItem(run_id=run_id, company_id=self.ids[company], item_key=f"{company}:{field_id}:2024", observation_id=obs_id, payload={})
                s.add(item)
                s.flush()
                s.add(m.ReviewItemObservation(review_item_id=item.id, observation_id=obs_id))

    def result(self, run_id: str, company: str, *, documents=1, held=0, reason="passages_silent", field_id="scope1_emissions"):
        """The run's result record of a company: how many documents it read and held, and why a field is not found."""
        record = {"documents": [{}] * documents, "held_documents": [{}] * held, "fields": [{"field_id": field_id, "not_found_reason": reason}]}
        with transaction(self.dsn) as s:
            s.add(m.RunResult(run_id=run_id, result_key=company, company_id=self.ids[company], result=record))

    def counts(self) -> tuple:
        with transaction(self.dsn) as s:
            return tuple(s.scalar(select(func.count()).select_from(t)) for t in (m.FieldObservation, m.ReviewItem, m.CompanyFact))


@pytest.fixture
def world(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "state", postgres_dsn=pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[current_user] = lambda: ANALYST
    yield World(TestClient(app), settings)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(current_user, None)


def test_create_and_list(world):  # AC-1, AC-2, AC-4, AC-21b
    r = world.http.post("/api/benchmarks", json={"name": "MSCI pilot"})
    assert r.status_code == 201
    assert len(r.json()["benchmark_id"]) == 15 and r.json()["benchmark_id"].startswith("bm_")
    listed = world.http.get("/api/benchmarks").json()["benchmarks"]
    assert [(b["name"], b["provider"], b["companies"], b["runs"]) for b in listed] == [("MSCI pilot", None, 0, 0)]
    blank = world.http.post("/api/benchmarks", json={"name": "  "})
    assert (blank.status_code, blank.json()["detail"]) == (422, "Give the benchmark a name.")
    assert world.http.get("/api/benchmarks/bm_000000000000").json()["detail"] == "Benchmark not found"
    second = world.create("Second")
    world.http.patch(f"/api/benchmarks/{listed[0]['benchmark_id']}", json={"name": "MSCI pilot 2"})
    assert [b["name"] for b in world.http.get("/api/benchmarks").json()["benchmarks"]] == ["MSCI pilot 2", "Second"]
    assert second


def test_viewers_read_but_never_write(world):  # AC-3, AC-3b
    bid = world.create()
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    h = world.http
    writes = [
        h.post("/api/benchmarks", json={"name": "x"}), h.patch(f"/api/benchmarks/{bid}", json={"name": "x"}),
        world.upload(bid), h.put(f"/api/benchmarks/{bid}/mapping", json={"rows": []}),
        h.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}), h.put(f"/api/benchmarks/{bid}/classes", json={}),
        h.delete(f"/api/benchmarks/{bid}"),
    ]
    assert [r.status_code for r in writes] == [403] * 7
    assert h.get("/api/benchmarks").status_code == 200 and h.get(f"/api/benchmarks/{bid}").status_code == 200


def test_upload_matches_register_and_stores_provider_values_only(world):  # AC-5, 5b, 5c, 6, 7, 8
    bid = world.create()
    with transaction(world.dsn) as s:  # an accepted ARP fact for C1, to prove an upload leaves it alone
        record(s, [ObservationIn(company_id=world.ids["C1"], field_id="scope1_emissions", field_version=1, source_kind=m.SourceKind.MANUAL,
                                 period_end=date(2024, 12, 31), value=1180, value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT)])
    before = world.counts()
    r = world.upload(bid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source_slug"] == "msci" and body["period_ends"] == ["2024-12-31"]
    assert body["upload"] == {
        "file_name": "f.csv", "rows": 4, "issuers": 3, "matched": 2, "blank_values": 0, "collisions": [], "unchanged": False,
        "metrics": [{"code": "SCOPE1", "name": "Scope 1 emissions", "data_type": "number"},
                    {"code": "NET_ZERO", "name": "Net zero target", "data_type": "string"}],
        "unmatched": [{"isin": "US9999999999", "cik": None, "lei": None, "name": "Unknown Co"}],
    }
    with transaction(world.dsn) as s:
        got = sorted((o.field_id, o.value) for o in s.scalars(select(m.FieldObservation).where(m.FieldObservation.load_id == body["load_id"])))
        source = s.scalar(select(m.DataSource).where(m.DataSource.slug == "msci"))
        assert (source.kind, source.licence, source.id_scheme) == ("file", "internal_only", None)
        facts = s.scalars(select(m.CompanyFact).where(m.CompanyFact.field_id == "scope1_emissions")).all()
        assert [f.value for f in facts] == [1180]
    assert got == [("prov:msci:net_zero", "Yes"), ("prov:msci:scope1", 1000.5), ("prov:msci:scope1", 1200)]
    after = world.counts()
    assert after[0] == before[0] + 3 and after[1] == before[1]
    again = world.upload(bid).json()["upload"]
    assert (again["unchanged"], again["rows"], again["matched"]) == (True, 4, 2)
    assert world.counts() == after


def test_upload_reads_xlsx_wide_and_semicolon_files(world):  # AC-9, AC-10, AC-11
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["ISIN", "Name", "Fiscal_Year", "Scope 1", "Board Independence %"])
    ws.append(["US0000000001", "Alpha Corp", 2024, 1200, 45.5])
    ws.append(["US0000000001", "Alpha Corp", 2025, 1300, 50])
    wb.create_sheet().append(["isin", "other_metric"])
    out = io.BytesIO()
    wb.save(out)
    bid = world.create()
    r = world.http.post(f"/api/benchmarks/{bid}/source", data={"provider": "tpi"}, files={"file": ("t.xlsx", out.getvalue())})
    assert r.status_code == 200, r.text
    assert [(x["code"], x["data_type"]) for x in r.json()["upload"]["metrics"]] == [("Scope 1", "number"), ("Board Independence %", "number")]
    with transaction(world.dsn) as s:
        got = sorted((o.field_id, str(o.period_end), o.value) for o in s.scalars(select(m.FieldObservation)))
    assert got == [("prov:tpi:board_independence", "2024-12-31", 45.5), ("prov:tpi:board_independence", "2025-12-31", 50),
                   ("prov:tpi:scope_1", "2024-12-31", 1200), ("prov:tpi:scope_1", "2025-12-31", 1300)]

    other = world.create()
    r = world.upload(other, "isin;value_a\nUS0000000001;1.234,5\n", provider="other", provider_name="Acme Data", period_end="2024-12-31")
    assert r.json()["source_slug"] == "bench_acme_data"
    with transaction(world.dsn) as s:
        assert [o.value for o in s.scalars(select(m.FieldObservation).where(m.FieldObservation.field_id == "prov:bench_acme_data:value_a"))] == [1234.5]

    blank = world.create()
    r = world.upload(blank, "isin,period_end,m1,m2,m3,m4,m5\nUS0000000001,2024-12-31,NA,N/A,n/a,-,\n")
    assert r.json()["upload"]["blank_values"] == 5
    with transaction(world.dsn) as s:
        states = {o.value_state for o in s.scalars(select(m.FieldObservation).where(m.FieldObservation.field_id.like("prov:msci:m%")))}
    assert states == {"not_found"}


def test_upload_refusals(world):  # AC-12, AC-12b, AC-13
    bid = world.create()
    world.settings.max_upload_bytes = 100
    refusals = [
        (world.upload(bid, "x" * 200), 413, "File is larger than the 0 MB upload limit."),
    ]
    world.settings.max_upload_bytes = 100_000_000
    wide501 = "isin,period_end," + ",".join(f"m{i}" for i in range(501)) + "\nUS0000000001,2024-12-31\n"
    refusals += [
        (world.upload(bid, F1, file_name="f.pdf"), 415, "Upload a CSV or XLSX file."),
        (world.upload(bid, F1, provider="bloomberg"), 422, "Pick MSCI, ISS, TPI or Other."),
        (world.upload(bid, F1, provider="other"), 422, "Give the provider's name."),
        (world.upload(bid, "name,period_end,value\nx,2024-12-31,1\n"), 422, "The file needs an ISIN, CIK or LEI column."),
        (world.upload(bid, F1.replace("period_end,", "").replace("2024-12-31,", "")), 422, "Give the period end or add a period_end column."),
        (world.upload(bid, F1.replace("2024-12-31", "31.12.2024", 1)), 422, "Row 2: 31.12.2024 is not a date (use YYYY-MM-DD)."),
        (world.upload(bid, F1.split("\n")[0] + "\n"), 422, "The file has no data rows."),
        (world.upload(bid, wide501), 422, "The file has 501 data points; the limit is 500."),
        (world.upload(bid, "isin,period_end,Scope 1,SCOPE_1\nUS0000000001,2024-12-31,1,2\n"), 422, "Scope 1 and SCOPE_1 become the same field; rename one."),
    ]
    for r, status, detail in refusals:
        assert (r.status_code, r.json()["detail"]) == (status, detail)
    with transaction(world.dsn) as s:
        assert s.scalar(select(func.count()).select_from(m.SourceLoad)) == 0

    assert world.upload(bid).status_code == 200  # source msci now holds SCOPE1
    clash = world.upload(world.create(), "isin,period_end,metric_code,value\nUS0000000001,2024-12-31,Scope1,3\n").json()
    assert clash["upload"]["collisions"] == ["Scope1"] and clash["upload"]["metrics"] == []
    both = world.upload(world.create(), "isin,cik,period_end,metric_code,value\nUS0000000001,0000000002,2024-12-31,NEW1,3\n").json()
    assert both["upload"]["unmatched"] and both["upload"]["matched"] == 0  # one issuer naming two companies matches none


def test_template(world):  # AC-14
    r = world.http.get("/api/benchmarks/template.csv")
    assert r.text == "isin,cik,lei,name,period_end,metric_code,metric_name,unit,value\n" and r.headers["content-type"].startswith("text/csv")


def test_schema_picks_suggest_mapping(world):  # AC-15..19b, AC-21
    bid = world.create()
    assert world.http.put(f"/api/benchmarks/{bid}/mapping", json={"rows": []}).status_code == 409
    assert world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "S"}).json()["detail"] == "Upload the provider's data first."
    world.upload(bid)
    assert world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "nope"}).json()["detail"] == "Schema nope is not registered."
    assert world.http.put(f"/api/benchmarks/{bid}/mapping", json={"rows": []}).json()["detail"] == "Pick a schema first."

    def rows(r):
        return [(x["provider_code"], x["field_id"], x["tolerance_pct"], x["confirmed"]) for x in r.json()["mapping"]]

    picked = world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "S"})
    assert rows(picked) == [("SCOPE1", "scope1_emissions", 1.0, False), ("NET_ZERO", "net_zero_target", 0, False)]
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 2, 1))
    again = world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "S"})
    assert [(r[0], r[2], r[3]) for r in rows(again)] == [("SCOPE1", 2, True), ("NET_ZERO", 0, False)]
    assert rows(world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "T"})) == [("SCOPE1", "ghg_scope_1", 1.0, False), ("NET_ZERO", None, 0, False)]

    bad = [({"provider_code": "XYZ", "field_id": None}, "XYZ is not in the provider's file."),
           ({"provider_code": "SCOPE1", "field_id": "fld_unknown"}, "fld_unknown is not a field of T."),
           ({"provider_code": "SCOPE1", "field_id": None, "tolerance_pct": 120}, "Tolerance must be between 0 and 100 %."),
           ({"provider_code": "SCOPE1", "field_id": None, "scale": 0}, "Scale must be above 0.")]
    for row, detail in bad:
        r = world.http.put(f"/api/benchmarks/{bid}/mapping", json={"rows": [{"tolerance_pct": 1, "scale": 1, "confirmed": False, **row}]})
        assert (r.status_code, r.json()["detail"]) == (422, detail)

    world.upload(bid, "isin,period_end,metric_code,metric_name,value\nUS0000000001,2024-12-31,SCOPE1,Scope 1 emissions,5\n"
                      "US0000000001,2024-12-31,WATER_USE,Water withdrawal,7\n")
    assert [(r[0], r[1]) for r in rows(world.http.get(f"/api/benchmarks/{bid}"))] == [("SCOPE1", "ghg_scope_1"), ("WATER_USE", None)]


def test_suggestion_ties_and_floor(world):  # AC-16b
    csv = "isin,period_end,metric_code,metric_name,value\nUS0000000001,2024-12-31,SCOPE_1,Scope 1,1\nUS0000000001,2024-12-31,CRX,Climate exposure score rating,2\n"
    bid = world.create()
    world.upload(bid, csv)
    r = world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "U"})
    assert [(x["provider_code"], x["field_id"]) for x in r.json()["mapping"]] == [("SCOPE_1", "scope_east"), ("CRX", None)]


def test_run_creates_an_argus_flow(world):  # AC-22, 22b, 22c, 23, 24
    bid = world.create()
    assert world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}).json()["detail"] == "Upload the provider's data first."
    world.upload(bid)
    assert world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}).json()["detail"] == "Pick a schema first."
    world.http.patch(f"/api/benchmarks/{bid}", json={"schema_id": "S"})
    r = world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 1990})
    assert (r.status_code, r.json()["detail"]) == (422, "Pick a reporting year.")
    with transaction(world.dsn) as s:
        s.add(m.CompanyIdentifier(company_id=world.ids["C1"], scheme="UNIVERSE", value="U-ALPHA"))
    flow_id = world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}).json()["flow_id"]
    flow = world.http.get(f"/api/argus/flows/{flow_id}").json()
    assert [(c["company_id"], c["entity_id"], c["name"], c["isin"], c["cik"]) for c in flow["companies"]] == [
        ("U-ALPHA", str(world.ids["C1"]), "Alpha Corp", "US0000000001", None),
        (str(world.ids["C2"]), str(world.ids["C2"]), "Beta Inc", None, "0000000002"),
    ]
    assert (flow["reporting_year"], flow["started_from"], flow["step"], flow["benchmark"]) == (2024, "Benchmark", 2, {"benchmark_id": bid, "name": "MSCI pilot"})
    assert flow["schema_choice"] == {"kind": "schema", "schema_id": "S", "version": 1, "profile": None, "pinned": False}
    queued = world.http.get(f"/api/benchmarks/{bid}").json()["runs"]
    assert [(x["flow_id"], x["reporting_year"], x["run_id"], x["status"], x["step"]) for x in queued] == [(flow_id, 2024, None, None, 2)]

    def start(f):
        f.run_id = "R2"
        f.settings.profile = "fast"

    FlowStore(world.dsn, world.settings.runs_dir / "_flows").update(flow_id, start)
    with transaction(world.dsn) as s:
        s.add(m.Run(run_id="R2", run_type="extraction", status=m.RunStatus.COMPLETED))
    (run,) = world.http.get(f"/api/benchmarks/{bid}").json()["runs"]
    assert (run["run_id"], run["profile"], run["schema_version"], run["status"]) == ("R2", "fast", 1, "completed")

    nobody = world.create()
    world.upload(nobody, "isin,period_end,metric_code,value\nUS7777777777,2024-12-31,M,1\n")
    world.http.patch(f"/api/benchmarks/{nobody}", json={"schema_id": "S"})
    assert world.http.post(f"/api/benchmarks/{nobody}/runs", json={"reporting_year": 2024}).json()["detail"] == "No company of the file is in the company register."


def _fixture_k(world, profile=None):
    """Benchmark with provider SCOPE1 values for C1..C5 on 2024-12-31 and one started run R (spec fixture K)."""
    csv = "isin,cik,period_end,metric_code,metric_name,unit,value\n" + "".join(
        f"{i},{c},2024-12-31,SCOPE1,Scope 1 emissions,t,{v}\n" for i, c, v in [
            ("US0000000001", "", "1200"), ("", "0000000002", "1000.5"), ("US0000000003", "", ""), ("US0000000004", "", "50"), ("US0000000005", "", "")])
    bid = world.ready(csv)
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 1, 1))
    world.run(bid, "R", profile=profile)
    for company, value, state, cite in [("C1", 1205, "found", {}), ("C2", 1100, "found", {"page": 14, "quote": "Scope 1: 1,100 t"}),
                                        ("C3", 7, "found", {}), ("C4", None, "not_found", {})]:
        world.arp("R", company, "scope1_emissions", value, state, canonical=value, **cite)
    world.result("R", "C4")  # ARP read one document and found nothing in it
    return bid


def _rows(world, bid, **params):
    r = world.http.get(f"/api/benchmarks/{bid}/comparison", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_comparison_outcomes_and_metrics(world):  # AC-25, 25b, 25c, 33, 37, 39
    bid = _fixture_k(world)
    before = world.counts()
    body = _rows(world, bid, run_id="R")
    assert [(r["company_name"], r["outcome"]) for r in body["rows"]] == [
        ("Alpha Corp", "equal"), ("Beta Inc", "different"), ("Delta plc", "provider_only"), ("Epsilon SA", "both_empty"), ("Gamma AG", "arp_only")]
    (f,) = body["fields"]
    assert f["counts"] == {"equal": 1, "different": 1, "arp_only": 1, "provider_only": 1, "no_result": 0, "both_empty": 1}
    assert (f["agreement"], f["agreement_low"], f["agreement_high"], f["coverage"], f["pass"]) == (0.5, 0.0945, 0.9055, 0.6667, False)
    by = {r["company_name"]: r for r in body["rows"]}
    assert by["Epsilon SA"]["arp"] is None and by["Delta plc"]["arp"]["value_state"] == "not_found"
    beta = by["Beta Inc"]["arp"]
    assert (beta["value"], beta["unit"], beta["page"], beta["quote"], beta["doc_id"], beta["item_key"], beta["period_end"]) == (
        1100, "t", 14, "Scope 1: 1,100 t", "D", "C2:scope1_emissions:2024", "2024-12-31")
    assert world.counts() == before


def test_no_result_coverage_and_thresholds(world):  # AC-25b, AC-25c
    csv = "isin,period_end,metric_code,metric_name,unit,value\nUS0000000001,2024-12-31,SCOPE1,Scope 1 emissions,t,1200\n" \
          "US0000000003,2024-12-31,SCOPE1,Scope 1 emissions,t,5\nUS0000000006,2024-12-31,SCOPE1,Scope 1 emissions,t,80\n"
    bid = world.ready(csv)
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 1, 1))
    world.run(bid, "R")
    world.arp("R", "C1", "scope1_emissions", 1200)
    world.arp("R", "C3", "scope1_emissions", 9)
    body = _rows(world, bid)
    assert {r["company_name"]: r["outcome"] for r in body["rows"]} == {"Alpha Corp": "equal", "Gamma AG": "different", "Zeta NV": "no_result"}
    f = body["fields"][0]
    assert (f["counts"]["no_result"], f["coverage"], f["pass"]) == (1, 0.6667, False)
    assert world.http.patch(f"/api/benchmarks/{bid}", json={"pass_agreement": 0.5, "pass_coverage": 0.6}).status_code == 200
    assert _rows(world, bid)["fields"][0]["pass"] is True
    bad = world.http.patch(f"/api/benchmarks/{bid}", json={"pass_coverage": 1.5})
    assert (bad.status_code, bad.json()["detail"]) == (422, "Thresholds are between 0 and 1.")


def test_default_run_and_period_follow_the_flows(world):  # AC-31, 31b, 32
    csv = "isin,period_end,metric_code,metric_name,value\nUS0000000001,2024-12-31,SCOPE1,Scope 1 emissions,5\nUS0000000001,2025-12-31,SCOPE1,Scope 1 emissions,5\n"
    bid = world.ready(csv)
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 1, 1))
    assert world.http.get(f"/api/benchmarks/{bid}/comparison").json()["detail"] == "Run the benchmark first."
    world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024})  # a flow that Argus has not started
    assert world.http.get(f"/api/benchmarks/{bid}/comparison").status_code == 409
    world.run(bid, "R", year=2024)
    world.run(bid, "R4", year=2025)
    with transaction(world.dsn) as s:  # R started later than R4, but its flow is older
        s.get(m.Run, "R").created_at = datetime(2026, 12, 9, tzinfo=UTC)
    assert world.http.get(f"/api/benchmarks/{bid}").json()["period_ends"] == ["2024-12-31", "2025-12-31"]
    body = _rows(world, bid)
    assert (body["run"]["run_id"], body["period_end"]) == ("R4", "2025-12-31")
    assert world.http.get(f"/api/benchmarks/{bid}/comparison", params={"run_id": "nope"}).json()["detail"] == "Run not found"
    only_2024 = world.ready("isin,period_end,metric_code,metric_name,value\nUS0000000001,2024-12-31,SCOPE1,Scope 1 emissions,5\n")
    world.confirm(only_2024, ("SCOPE1", "scope1_emissions", 1, 1))
    world.run(only_2024, "R5", year=2025)
    assert _rows(world, only_2024)["period_end"] == "2024-12-31"  # no period of the run's year: the newest


def test_basis_rows_and_other_runs_do_not_pair(world):  # AC-30
    bid = _fixture_k(world)
    with transaction(world.dsn) as s:
        record(s, [ObservationIn(company_id=world.ids["C5"], field_id="scope1_emissions", field_version=1, source_kind=m.SourceKind.EXTRACTION,
                                 run_id="R", period_end=date(2024, 12, 31), basis="segment:Grid", value=9, value_state=m.ValueState.FOUND, canonical_value=9)],
               apply_facts=False)
    row = next(r for r in _rows(world, bid, run_id="R")["rows"] if r["company_name"] == "Epsilon SA")
    assert (row["arp"], row["outcome"]) == (None, "both_empty")


def test_comparison_csv(world):  # AC-34
    bid = _fixture_k(world)
    r = world.http.get(f"/api/benchmarks/{bid}/comparison.csv", params={"run_id": "R"})
    lines = r.text.split("\n")
    assert r.headers["content-type"].startswith("text/csv") and "\r" not in r.text
    assert r.headers["content-disposition"] == f'attachment; filename="benchmark-{bid}-2024-12-31.csv"'
    assert lines[0].startswith("company_id,company,provider_code") and lines[0].endswith(",class,stage")
    assert len(lines) == 7 and lines[-1] == ""
    assert lines[2].split(",")[1:6] == ["Beta Inc", "SCOPE1", "scope1_emissions", "2024-12-31", "different"]
    assert lines[2].endswith(',1000.5,t,1100,t,2024-12-31,14,"Scope 1: 1,100 t",,')


def test_classes(world):  # AC-35, 35b, 35c, 35d, 36, 36b
    bid = _fixture_k(world)
    world.run(bid, "R4")
    for company in ("C2",):
        world.arp("R4", company, "scope1_emissions", 1100)

    def put(company="C2", error_class="arp_wrong", run_id="R", **extra):
        return world.http.put(f"/api/benchmarks/{bid}/classes", json={
            "run_id": run_id, "company_id": str(world.ids[company]) if company in world.ids else company, "provider_code": "SCOPE1",
            "period_end": "2024-12-31", "class": error_class, **extra})

    before = world.counts()
    assert put().status_code == 200
    body = _rows(world, bid, run_id="R")
    assert next(r for r in body["rows"] if r["company_name"] == "Beta Inc")["class"] == "arp_wrong"
    assert body["fields"][0]["classes"]["arp_wrong"] == 1
    assert put("C1", "definition").json()["detail"] == "Only a difference can be classified."
    assert put(run_id="nope").json()["detail"] == "Run not found"
    assert put("C6").json()["detail"] == "Row not found"
    assert put(stage="ranking").status_code == 200
    assert next(r for r in _rows(world, bid, run_id="R")["rows"] if r["company_name"] == "Beta Inc")["stage"] == "ranking"
    wrong = put("C3", "provider_wrong", stage="parsing")
    assert (wrong.status_code, wrong.json()["detail"]) == (422, "A stage goes only with ARP wrong.")
    other_run = next(r for r in _rows(world, bid, run_id="R4")["rows"] if r["company_name"] == "Beta Inc")
    assert other_run["class"] is None  # the class belongs to run R
    assert put(error_class=None).status_code == 200
    assert _rows(world, bid, run_id="R")["fields"][0]["classes"]["arp_wrong"] == 0
    assert world.counts() == before


def test_unconfirmed_and_unmapped_rows_stay_out(world):  # AC-39, 39a
    csv = F1.replace("US9999999999,,Unknown Co,2024-12-31,SCOPE1,Scope 1 emissions,t,5\n", "")
    bid = world.ready(csv)
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 1, 1), ("NET_ZERO", "net_zero_target", 0, 1))
    world.run(bid, "R")
    assert [(r["company_name"], r["provider_code"]) for r in _rows(world, bid)["rows"]] == [
        ("Alpha Corp", "SCOPE1"), ("Alpha Corp", "NET_ZERO"), ("Beta Inc", "SCOPE1")]
    world.http.put(f"/api/benchmarks/{bid}/mapping", json={"rows": [
        {"provider_code": "SCOPE1", "field_id": None, "tolerance_pct": 1, "scale": 1, "confirmed": True},
        {"provider_code": "NET_ZERO", "field_id": "net_zero_target", "tolerance_pct": 0, "scale": 1, "confirmed": False}]})
    body = _rows(world, bid)
    assert (body["fields"], body["rows"]) == ([], [])


def test_delete_keeps_provider_values_and_flows(world):  # AC-38
    bid = world.ready()
    flow_id = world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}).json()["flow_id"]
    before = world.counts()
    assert world.http.delete(f"/api/benchmarks/{bid}").status_code == 204
    assert world.http.get(f"/api/benchmarks/{bid}").status_code == 404
    assert world.counts() == before and world.http.get(f"/api/argus/flows/{flow_id}").status_code == 200
    assert world.http.delete(f"/api/benchmarks/{bid}").status_code == 404


def test_a_company_under_two_isins_enters_the_flow_once(world):  # review: share classes
    with transaction(world.dsn) as s:
        s.add(m.CompanyIdentifier(company_id=world.ids["C1"], scheme="ISIN", value="US0000000011"))
    csv = "isin,period_end,metric_code,metric_name,value\nUS0000000001,2024-12-31,SCOPE1,Scope 1 emissions,5\nUS0000000011,2024-12-31,SCOPE1,Scope 1 emissions,6\n"
    bid = world.ready(csv)
    flow_id = world.http.post(f"/api/benchmarks/{bid}/runs", json={"reporting_year": 2024}).json()["flow_id"]
    flow = world.http.get(f"/api/argus/flows/{flow_id}").json()
    assert [(c["isin"], c["name"]) for c in flow["companies"]] == [("US0000000001", "Alpha Corp")]


def test_a_class_ends_with_the_difference(world):  # review: a mark on a row that became equal
    bid = _fixture_k(world)
    body = {"run_id": "R", "company_id": str(world.ids["C2"]), "provider_code": "SCOPE1", "period_end": "2024-12-31", "class": "arp_wrong"}
    assert world.http.put(f"/api/benchmarks/{bid}/classes", json=body).status_code == 200
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 20, 1))  # 1100 against 1000.5 is now within tolerance
    found = _rows(world, bid, run_id="R")
    assert next(r for r in found["rows"] if r["company_name"] == "Beta Inc")["class"] is None
    assert found["fields"][0]["classes"]["arp_wrong"] == 0
    assert world.http.put(f"/api/benchmarks/{bid}/classes", json={**body, "class": None}).status_code == 200



def test_not_found_without_a_document_is_no_result(world):  # AC-25d
    csv = "isin,period_end,metric_code,metric_name,unit,value\n" + "".join(
        f"US000000000{n},2024-12-31,SCOPE1,Scope 1 emissions,t,{v}\n" for n, v in [(4, 50), (6, 60), (7, 70), (8, 90)])
    bid = world.ready(csv)
    world.confirm(bid, ("SCOPE1", "scope1_emissions", 1, 1))
    world.run(bid, "R")
    for company in ("C4", "C6", "C7", "C8"):
        world.arp("R", company, "scope1_emissions", None, "not_found", canonical=None)
    world.result("R", "C4")
    world.result("R", "C6", documents=0)
    world.result("R", "C7", documents=0, held=1)
    world.result("R", "C8", reason="held")
    rows = {r["company_name"]: r for r in _rows(world, bid)["rows"]}
    assert {k: (r["outcome"], r["arp_reason"], r["arp"] is None) for k, r in rows.items()} == {
        "Delta plc": ("provider_only", None, False), "Zeta NV": ("no_result", "no_documents", True),
        "Eta Oy": ("no_result", "documents_held", True), "Theta Ltd": ("no_result", "field_held", True)}
    with transaction(world.dsn) as s:
        s.execute(m.RunResult.__table__.delete().where(m.RunResult.company_id == world.ids["C4"]))
    gone = {r["company_name"]: r for r in _rows(world, bid, run_id="R")["rows"]}["Delta plc"]
    assert (gone["outcome"], gone["arp_reason"]) == ("no_result", "no_result_row")
