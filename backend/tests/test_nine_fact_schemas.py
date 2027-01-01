"""The check over all nine schemas Argus Setup offers (spec nine-fact-schemas: AC-29, AC-30, AC-31, AC-36, AC-37)."""

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp import presets
from arp.cli.extraction import extract_app
from arp.db.fields import FIELD_LIFECYCLE, SchemaRegistry
from arp.presets.green_core import core_fields
from arp.presets.registry import PRESETS, SETUP_SCHEMAS
from arp.runtime.extraction_kinds import setup_group
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.schema_template import open_entries

# Name and number of fields of each, in the order Setup shows them.
NINE = {
    "sch_ai": ("AI", 14), "sch_green_lowcarbon": ("Green revenue, CapEx and OpEx", 17), "sch_eu_taxonomy": ("EU Taxonomy", 37),
    "sch_nature_numbers": ("Nature", 31), "sch_facts_pay": ("Executive pay", 87), "sch_facts_green_bonds": ("Green bonds", 33),
    "sch_proxy": ("Proxy statement", 97), "sch_company_profile": ("Company profile", 24), "sch_transition": ("Transition", 67),
}
# Field id to [version, fingerprint] of every shipped field on main 909ff863, before the nine were built.
BEFORE = json.loads((Path(__file__).parent / "fixtures" / "nine_schemas_fields_909ff863.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def nine():
    return {schema_id: PRESETS[schema_id]() for schema_id in SETUP_SCHEMAS}


def _fingerprint(field: FieldDefinition) -> str:
    body = field.model_dump(mode="json", exclude={*FIELD_LIFECYCLE, "version"}, exclude_defaults=True)
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def test_setup_offers_the_nine_with_their_names_and_sizes(nine):
    assert {i: (s.name, len(s.fields)) for i, s in nine.items()} == NINE
    assert list(nine) == list(NINE)


def test_a_core_field_reads_the_same_in_every_schema_that_holds_it(nine):
    core = {f.field_id for f in core_fields()}
    assert len(core) == 12
    for field_id in core:
        held = [f for s in nine.values() for f in s.fields if f.field_id == field_id]
        assert len(held) >= 2 and len({(f.version, _fingerprint(f)) for f in held}) == 1, field_id


def test_a_new_field_asks_for_no_category_industry_or_estimate(nine):
    for field in (f for s in nine.values() for f in s.fields if f.field_id not in BEFORE):
        asked = " ".join((field.name, field.description, field.extraction_instructions))
        assert not any(word in asked for word in ("green_categories_v1", "NACE", "estimate")), field.field_id
        assert "calculate" not in f"{field.name} {field.description}" or field.field_id == "fp_metric_formula", field.field_id


def test_a_field_has_a_higher_version_where_it_changed_and_the_same_elsewhere(nine):
    for field in (f for s in nine.values() for f in s.fields if f.field_id in BEFORE):
        version, fingerprint = BEFORE[field.field_id]
        changed = _fingerprint(field) != fingerprint
        assert field.version > version if changed else field.version == version, field.field_id


def test_no_field_of_the_nine_has_an_open_entry(nine):
    assert {f.field_id: open_entries(f) for s in nine.values() for f in s.fields if open_entries(f)} == {}


def test_an_update_releases_the_new_versions_over_the_old_ones(pg):
    registry = SchemaRegistry(pg)
    old = json.loads((Path(__file__).parent / "fixtures" / "sch_facts_pay_d342a6e8.json").read_text(encoding="utf-8"))
    registry.release_builtin(DataPointSchema.model_validate(old), released_by="test")
    result = CliRunner().invoke(extract_app, ["presets", "install-builtins"])
    assert result.exit_code == 0, result.output
    rows = {r["schema_id"]: r for r in registry.overview()}
    assert all(rows[i]["latest_version"] == rows[i]["latest_released_version"] and rows[i]["field_count"] == NINE[i][1] for i in SETUP_SCHEMAS)
    assert set(PRESETS) <= set(rows)
    assert {i for i in rows if setup_group(i, lambda _id: False)} == set(SETUP_SCHEMAS)  # nothing ARP ships shows up as a person's own


def test_a_new_field_has_search_words_of_its_own_in_three_languages(nine):
    """The data files list the words by language; the three profile fields built in code are listed here with one word of each."""
    words = {f["id"]: f["keywords"] for path in (Path(presets.__file__).parent / "data").glob("facts_*.json")
             for data in [json.loads(path.read_text(encoding="utf-8"))] for f in (*data.get("fields", []), *(f for t in data["object_types"] for f in t["features"]))}
    in_code = {"cp_products": ("products and services", "Produktportfolio", "gamme de produits"), "cp_customers": ("customer base", "Kunden", "clientèle"),
               "cp_structure": ("business units", "Konzernstruktur", "structure du groupe")}
    for schema in nine.values():
        new = [f for f in schema.fields if f.field_id not in BEFORE]
        assert len({tuple(f.seed_keywords) for f in new}) == len(new), schema.schema_id
        for f in new:
            by_language = words.get(f.field_id)
            assert all(by_language[k] for k in ("en", "de", "fr")) if by_language else set(in_code[f.field_id]) <= set(f.seed_keywords), f.field_id
