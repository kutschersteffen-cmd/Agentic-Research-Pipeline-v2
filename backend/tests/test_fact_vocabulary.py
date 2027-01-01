"""Slice 5 of the spec page-reading-fact-vocabulary: the two vocabularies, the run page's data, the sample and its score."""

import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from typer.testing import CliRunner

from arp.api.main import app
from arp.checks.plausibility import check_percentage
from arp.cli import golden_set as cli
from arp.config import Settings, get_settings
from arp.db.runs import RunStore
from arp.golden_set.fact_sample import COLUMNS, score_sample, write_sample
from arp.golden_set.facts import case_problems
from arp.normalise.value import printed_amount, typed_value
from arp.presets.registry import PRESETS
from arp.schemas.common import RunManifest
from arp.schemas.datapoints import ExtractedField, FieldDefinition, PeriodValue
from arp.schemas.golden_set import FactCase
from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_object_types import _document, _fact, _Models, _object, _page, _run
from tests.test_object_types_run import _answers, settings  # noqa: F401 - `settings` is a fixture
from tests.test_object_types_run import _run as _stored_run

pytestmark = pytest.mark.usefixtures("reads_passages")

CEMENT, PAY = PRESETS["sch_facts_cement"](), PRESETS["sch_facts_pay"]()


def _field(field_id: str) -> FieldDefinition:
    return next(f for f in (*CEMENT.fields, *PAY.fields) if f.field_id == field_id)


# --- The vocabularies ---


def test_the_presets_have_the_object_types_of_the_spec():  # AC-49, AC-50
    assert [t.type_id for t in CEMENT.object_types] == ["emissions", "target", "production", "project"]
    assert [t.type_id for t in PAY.object_types] == ["pay_component", "pay_metric", "executive", "pay_safeguard", "pay_governance"]
    assert (len(CEMENT.fields), len(PAY.fields)) == (20, 87)
    assert list(PRESETS)[-8:] == ["sch_facts_cement", "sch_facts_pay", "sch_facts_green_bonds", "sch_facts_esg_general", "sch_facts_esg_sector", "sch_ai", "sch_proxy", "sch_transition"]


@pytest.mark.parametrize("field", [*CEMENT.fields, *PAY.fields], ids=lambda f: f.field_id)
def test_every_feature_is_optional_and_defined(field):
    assert field.required is False and field.high_risk is False and field.seed_keywords
    assert bool(field.allowed_values) == (field.data_type == "enum")
    assert (field.applicability_rules is None) == field.field_id.startswith("fp_")
    if field.field_id.endswith("_year"):
        assert (field.check_config.min_value, field.check_config.max_value) == (1900, 2100)


def test_heat_per_tonne_is_read_in_megajoules():  # AC-50a
    pv = PeriodValue(value=3600.0, raw_value_text="3,600", unit_text="MJ/t", period_text="2025")
    assert typed_value(_field("fc_thermal_energy_intensity"), pv, fiscal_year_end=None).canonical_value == pytest.approx(1.0, abs=0.001)


@pytest.mark.parametrize("field_id, value, outcome", [
    ("fp_component_cap_pct_of_target", 200, "pass"), ("fp_component_cap_pct_of_target", 1001, "fail"),
    ("fp_metric_weight_pct", 101, "fail"), ("fc_target_reduction_pct", -30, "fail")])
def test_a_percentage_may_pass_100_only_where_the_field_allows_it(field_id, value, outcome):
    row = ExtractedField(field_id=field_id, field_name="x", value=value, confidence=1, grounded=True)
    assert check_percentage(_field(field_id), row, None)[0].outcome == outcome


@pytest.mark.parametrize(("field_id", "value", "unit", "canonical"), [
    ("fp_component_cap_pct_of_target", 200, "%", 200),
    ("fp_component_cap_pct_of_target", 300, "% of base salary", None),  # the printed base gives a mix-up away: a person looks
    ("fp_component_target_pct_of_base", 200, "% of target", None),
    ("fp_component_vesting_years", 18, "months", 1.5),
    ("fp_component_performance_years", 3, "year", 3),
    ("fc_project_abatement_t", 400_000, "t CO2", 400_000),
    ("fc_project_abatement_t", 400_000, "t CO2 per year", None),  # the reading is told to leave such words out
])
def test_units_as_reports_print_them(field_id, value, unit, canonical):
    typed = typed_value(_field(field_id), PeriodValue(value=value, unit_text=unit), fiscal_year_end=None)
    assert typed.canonical_value == (canonical if canonical is None else pytest.approx(canonical))


@pytest.mark.parametrize(("field_id", "raw", "value", "canonical"), [
    ("fp_metric_weight_pct", "over 3 years 45%", 45, 45),  # the time stands beside the value
    ("fp_component_performance_years", "3 years", 3, 3),  # here it is the value
])
def test_a_time_in_the_printed_text_is_the_unit_only_of_a_period(field_id, raw, value, canonical):
    typed = typed_value(_field(field_id), PeriodValue(value=value, raw_value_text=raw), fiscal_year_end=None)
    assert typed.canonical_value == canonical


def test_a_target_year_takes_no_scale_from_its_sentence():
    pv = PeriodValue(value=2030, unit_text="year", raw_value_text="cut emissions by 5 million metric tons by 2030")
    typed = typed_value(_field("fc_target_year"), pv, fiscal_year_end=None)
    assert (typed.canonical_value, typed.canonical_unit) == (2030, "year")


def test_a_percentage_takes_no_scale_from_its_sentence():
    raw = "cut emissions by 5 million metric tons, representing a 15 percent reduction"
    typed = typed_value(_field("fc_target_reduction_pct"), PeriodValue(value=15, unit_text="percent", raw_value_text=raw), fiscal_year_end=None)
    assert (typed.canonical_value, typed.canonical_unit, typed.scale_applied) == (15, "%", 1)
    assert printed_amount(15, "percent", raw) == (15, "percent")


async def test_a_target_has_the_period_of_the_report(pg):  # AC-42a
    quote = "The group will cut its emissions by 30 % by 2030"
    report = _document([_page("Contents"), _page("Climate targets of the group in 2025 and 2024", quote)])
    target = _object(
        _fact(30, quote, "fc_target_reduction_pct", "%", year=2030, net="gross"), _fact(2030, quote, "fc_target_year", None, year=2030),
        name="Reduction target 2030")
    rows = await _run(_Models(lambda _reading, prompt: [target] if "Object type: Climate target" in prompt else []), CEMENT, report)
    facts = {r.field_id: r for r in rows if r.object_type}
    assert facts.keys() == {"fc_target_reduction_pct", "fc_target_year"}
    assert {r.period_end for r in facts.values()} == {"2025-12-31"}
    assert not any("period_assumed" in r.qualifiers for r in facts.values())


# --- What the run page asks for ---


async def test_the_run_page_can_tell_facts_from_columns(pg, settings):  # AC-57, AC-57a  # noqa: F811
    from tests.test_object_types_run import TWO_TYPES

    store, run_id = await _stored_run(settings, TWO_TYPES, _Models(_answers), audited=False)
    client = TestClient(app)
    summary = client.get(f"/api/extraction/runs/{run_id}/results/summary").json()
    assert summary["object_fields"] == {
        "fc_scope1_t": {"type": "Emissions", "dated": True}, "fc_project_capex": {"type": "Project", "dated": True}}
    fields = client.get(f"/api/extraction/runs/{run_id}/results", params={"slim": True}).json()["results"][0]["fields"]
    assert [(f["object_type"], f["object_name"], f["basis"].split(":")[2]) for f in fields] == [
        ("emissions", "Group", "group"), ("emissions", "Group", "group"), ("project", "Lengfurt Plant", "lengfurt-plant")]


# --- The sample ---


@pytest.fixture
def store(pg, tmp_path, monkeypatch) -> RunStore:
    store = RunStore(pg, tmp_path / "runs")
    monkeypatch.setattr(cli, "_run_store", lambda: store)
    return store


def _facts_run(store: RunStore, count: int) -> str:
    facts = [{"field_id": "fc_scope1_t", "field_name": "Scope 1 emissions", "value": i, "unit": "Mt CO2", "period_end": "2025-12-31",
              "object_type": "emissions", "object_name": f"Site {i}", "basis": f"object:emissions:site-{i}:net=gross",
              "qualifiers": ["net=gross", "period_assumed"], "citations": [{"quote": f"Site {i}: {i} Mt", "page": 7}]} for i in range(count)]
    other = [{"field_id": "x", "field_name": "x", "value": 1}, {**facts[0], "value": None, "basis": "object:emissions:none"}]
    store.save_manifest(RunManifest(run_id="extraction_s", run_type="extraction", status="completed"))
    store.append_result("extraction_s", {"_key": "c1", "company_id": "c1", "issuer_key": "C1", "name": "Acme", "fields": facts + other})
    return "extraction_s"


def _cli(*args) -> tuple[int, str]:
    result = CliRunner().invoke(cli.golden_set_app, [str(a) for a in args])
    return result.exit_code, result.output


def test_the_same_seed_draws_the_same_rows(store, tmp_path):  # AC-54
    run = _facts_run(store, 200)
    a, b, small = tmp_path / "a.csv", tmp_path / "b.csv", tmp_path / "all.csv"
    for path in (a, b):
        assert _cli("fact-sample", "--run", run, "--size", 150, "--seed", 1, "--out", path)[0] == 0
    assert a.read_bytes() == b.read_bytes()
    rows = list(csv.DictReader(a.open()))
    assert len(rows) == 150 == len({r["item_key"] for r in rows}) and list(rows[0]) == COLUMNS
    n = rows[0]["value"]
    assert rows[0] == {
        "company": "Acme", "object": f"Site {n}", "feature": "Scope 1 emissions", "year": "2025", "value": n, "unit": "Mt CO2",
        "distinction": "net=gross", "quote": f"Site {n}: {n} Mt", "page": "7",
        "item_key": f"C1:fc_scope1_t:2025-12-31|object|emissions|site-{n}|net=gross", "right": ""}
    _cli("fact-sample", "--run", run, "--size", 500, "--out", small)
    assert len(list(csv.DictReader(small.open()))) == 200  # all of them when there are fewer


def _checked(path, answers: list[str]):
    with path.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["item_key", "right"])
        writer.writerows([f"key{i}", a] for i, a in enumerate(answers))
    return path


def test_the_score_has_the_lower_bound(tmp_path):  # AC-55
    code, output = _cli("fact-sample", "--score", _checked(tmp_path / "s.csv", ["yes"] * 149 + ["No"]))
    assert (code, output) == (0, "right 149, checked 150, 99.3 %, lower bound 96.3 %\n")


@pytest.mark.parametrize("answer", ["", "maybe"])
def test_an_unanswered_row_is_named(tmp_path, answer):  # AC-56
    code, output = _cli("fact-sample", "--score", _checked(tmp_path / "s.csv", ["yes", answer]))
    assert code == 1 and "key1" in output


def test_a_sheet_saved_by_a_german_excel_is_read(tmp_path):
    path = tmp_path / "checked.csv"
    _checked(path, ["yes", "no"])
    path.write_text("\ufeff" + path.read_text().replace(",", ";"))
    assert score_sample(path)[:2] == (1, 2)


def test_a_quote_never_runs_as_a_formula(tmp_path):
    path = tmp_path / "sample.csv"
    write_sample([dict.fromkeys(COLUMNS, "") | {"quote": "=1+1", "value": -5.0}], path)
    row = next(csv.DictReader(path.open()))
    assert (row["quote"], row["value"]) == ("'=1+1", "-5.0")


def test_a_sample_needs_a_run_or_a_file(store, tmp_path):
    assert _cli("fact-sample")[0] == 1
    assert _cli("fact-sample", "--run", "nope", "--out", tmp_path / "x.csv")[0] == 1


# --- The golden command ---

QUOTES = ["Gross Scope 1 emissions of the group 61.3 Mt CO2", "Investment in the Lengfurt project $ 500 million"]


def _case(field_id="fc_scope1_t", company="c1", year=2025, value=61_300_000, unit="t CO2", **distinguish) -> dict:
    return {"company": {"company_id": company, "name": "Acme Cement AG"}, "field_id": field_id, "year": year,
            "distinguish": distinguish, "value": value, "unit": unit}


@pytest.fixture
def golden_facts(pg, tmp_path, monkeypatch):
    def answer(_reading, prompt):
        if "Broken AG" in prompt:
            raise RuntimeError("the model did not answer")
        if "Object type: Emissions" in prompt:
            return [_object(_fact(61.3, QUOTES[0], unit="Mt CO2", page=1, level="group", net="gross", gas="co2"))]
        if "Object type: Decarbonisation project" in prompt:
            return [_object(_fact(500, QUOTES[1], "fc_project_capex", "$ million", page=1), name="Lengfurt"),
                    _object(_fact("ccs", QUOTES[1], "fc_project_technology", None, page=1), name="Lengfurt")]
        return []

    monkeypatch.setenv("ARP_PDF_PARSER", "text")  # no layout model
    get_settings.cache_clear()
    models = _Models(answer)
    monkeypatch.setattr(cli, "build_llm_client", lambda _s: models)
    monkeypatch.setattr(cli, "build_verifier_llm_client", lambda _s: models)
    monkeypatch.setattr(cli, "get_settings", lambda: Settings(
        evidence_profile="fulltext", cache_dir=tmp_path / "cache", documents_dir=tmp_path / "store"))
    folder = tmp_path / "reports" / "c1" / "sustainability_report"
    folder.mkdir(parents=True)
    title = "Acme Cement AG Sustainability Report 2025"
    make_pdf(folder / "acme-2025.pdf", [f"{title}\n{FILLER}\n" + "\n".join(f"{q}." for q in QUOTES)], n_pages=1)

    def run(cases, *args):
        path, out = tmp_path / "cases.json", tmp_path / "out.json"
        path.write_text(json.dumps(cases))
        code, output = _cli("facts", "--schema", "sch_facts_cement", "--cases", path, "--documents-dir", tmp_path / "reports", "--out", out, *args)
        return code, output, json.loads(out.read_text()) if out.exists() else None

    run.models = models
    return run


def test_a_missed_limit_fails_the_command(golden_facts):  # AC-53a
    code, output, report = golden_facts([_case(net="gross"), _case(net="net")], "--min-found", 0.9)
    assert code == 1 and "found 1 of 2" in output and "FAIL: found is below 90.0 %" in output
    assert [c["found"] for c in report["cases"]] == [True, False]
    assert report["grounded"] == report["confirmed"] == 1.0


@pytest.mark.parametrize("case, found", [
    (_case(value=61.5, unit="Mt CO2"), True),  # within 0.5 %
    (_case(value=61.7, unit="Mt CO2"), False),
    (_case(year=2024), False),
    (_case(year=None), True),
    (_case("fc_project_capex", value=500, unit="USD million"), True),  # a printed "$" is any dollar
    (_case("fc_project_capex", value=500, unit="EUR million"), False),
    (_case("fc_project_technology", value="ccs", unit=None), True),
    (_case("fc_project_technology", value="other", unit=None), False),
])
def test_a_case_is_found_by_field_year_answers_and_value(golden_facts, case, found):
    code, _, report = golden_facts([case])
    assert code == 0 and report["found"] == found


def test_a_company_that_cannot_be_read_counts_as_not_found(golden_facts):
    code, output, report = golden_facts([_case(), _case(company="c2")])
    assert code == 1 and "c2 could not be read" in output and (report["found"], report["total"]) == (1, 2)


@pytest.mark.parametrize("cases, named", [
    ([], "empty"), ([_case("nope")], "nope"), ([_case(net="maybe")], "net=maybe")])
def test_a_wrong_case_file_costs_no_model_call(golden_facts, cases, named):
    code, output, _ = golden_facts(cases)
    assert code == 1 and named in output and golden_facts.models.calls == []


@pytest.mark.parametrize("name, schema, count", [("cement", CEMENT, 10), ("pay", PAY, 20)])
def test_the_golden_cases_fit_their_vocabulary(name, schema, count):  # AC-52, AC-53: the cases, not the runs
    path = Path(__file__).parent / "golden" / "fact_vocabulary" / f"{name}.json"
    cases = TypeAdapter(list[FactCase]).validate_json(path.read_text(encoding="utf-8"))
    assert len(cases) == count and case_problems(cases, schema) == []


def test_an_unknown_preset_is_named(tmp_path):
    (tmp_path / "cases.json").write_text("[]")
    code, output = _cli("facts", "--schema", "nope", "--cases", tmp_path / "cases.json", "--documents-dir", tmp_path, "--out", tmp_path / "o.json")
    assert code == 1 and "Unknown preset: nope" in output
