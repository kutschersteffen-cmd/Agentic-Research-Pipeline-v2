
from arp.checks.plausibility import check_less_or_equal, check_part_of_whole, check_sum_to_target
from arp.db.fields import SchemaRegistry
from arp.presets.eu_taxonomy import build_eu_taxonomy_schema
from arp.presets.registry import PRESETS, install_preset
from arp.schemas.datapoints import FieldStatus
from arp.schemas.template_fill import filled
from tests.test_checks_plausibility import _field, _run

KPIS = ("turnover", "capex", "opex")
OBJ = ("ccm", "cca", "wtr", "ce", "ppc", "bio")


def _spec(fid):
    return next(f for f in build_eu_taxonomy_schema().fields if f.field_id == fid)


def _p(fid, v, period="2024-12-31"):
    return _field(fid, v, unit="%", period=period)


def test_schema_ids_and_drafts():
    schema = build_eu_taxonomy_schema()
    assert schema.schema_id == "sch_eu_taxonomy" and PRESETS["sch_eu_taxonomy"]().fields == filled(build_eu_taxonomy_schema()).fields
    by_id = {f.field_id: f for f in schema.fields}
    expected = []
    for k in KPIS:
        a = f"eut_{k}_aligned_pct"
        expected += [a, f"eut_{k}_eligible_not_aligned_pct", f"eut_{k}_not_eligible_pct",
                     *(f"eut_{k}_aligned_{o}_pct" for o in OBJ), f"eut_{k}_enabling_pct", f"eut_{k}_transitional_pct",
                     f"eut_{k}_total_amount"]
        ne = by_id[f"eut_{k}_not_eligible_pct"].check_config
        assert ne.sum_of == [a, f"eut_{k}_eligible_not_aligned_pct"] and ne.sum_target == 100
        assert all(by_id[f"eut_{k}_aligned_{o}_pct"].check_config.part_of == a for o in OBJ)
        assert all(by_id[f"eut_{k}_{x}_pct"].check_config.le_of == [a] for x in ("enabling", "transitional"))
        assert by_id[f"eut_{k}_total_amount"].data_type == "currency_amount"
        assert f"eut_{k}_aligned_by_objective_total" not in by_id
    assert [f.field_id for f in schema.fields][:len(expected)] == expected
    assert by_id["eut_nuclear_gas_reported"].allowed_values == ["yes", "no", "not_disclosed"]
    assert "eut_reporting_year" not in by_id and len(by_id) == 37  # every value carries its own year (spec nine-fact-schemas, AC-4)
    assert all(f.status == FieldStatus.DRAFT and not f.required for f in schema.fields)
    assert "Article 8" in by_id["eut_turnover_aligned_pct"].extraction_instructions
    assert "ISO 4217" in by_id["eut_capex_total_amount"].extraction_instructions


def _shares(not_eligible):
    spec = _spec("eut_turnover_not_eligible_pct")
    others = [_p("eut_turnover_aligned_pct", 40), _p("eut_turnover_eligible_not_aligned_pct", 35)]
    return _run(check_sum_to_target, spec, _p(spec.field_id, not_eligible), others)


def test_shares_sum_to_100_check():
    assert _shares(25).outcome == "pass"
    r = _shares(30)
    assert (r.check_id, r.outcome) == ("sum_target", "fail")


def test_aligned_le_eligible_relation():
    spec = _spec("eut_capex_enabling_pct")
    aligned = _p("eut_capex_aligned_pct", 20)
    assert _run(check_less_or_equal, spec, _p(spec.field_id, 10), [aligned]).outcome == "pass"
    assert _run(check_less_or_equal, spec, _p(spec.field_id, 25), [aligned]).outcome == "fail"
    obj = _spec("eut_capex_aligned_ccm_pct")
    assert _run(check_part_of_whole, obj, _p(obj.field_id, 25), [aligned]).outcome == "fail"


def _f(field_id, value, period="2024-12-31", unit="EUR"):
    return {"field_id": field_id, "value": value, "canonical_value": value, "canonical_unit": unit, "period_end": period}


def test_every_eu_taxonomy_field_is_high_risk():
    assert not [f.field_id for f in build_eu_taxonomy_schema().fields if not f.high_risk]


def test_every_eu_taxonomy_field_bumped_to_v2():
    assert not [f.field_id for f in build_eu_taxonomy_schema().fields if f.version < 2]


def test_eu_taxonomy_reinstall_over_released_v1_succeeds(pg):
    # a deployment that released the preset before high_risk existed: v1 fields, not high_risk
    reg = SchemaRegistry(pg)
    old = build_eu_taxonomy_schema().model_copy(deep=True)
    for f in old.fields:
        f.high_risk, f.version = False, 1
    s = reg.save(old)
    reg.release(s.schema_id, s.version)
    assert install_preset(build_eu_taxonomy_schema().schema_id, reg).version == 2
