"""Spec schema-per-extraction, slice 1: the list of kinds, its API and CLI, the readers found by text search (AC-2, AC-3, AC-4, AC-52)."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from arp.cli.extraction import extract_app
from arp.db.fields import SchemaRegistry
from arp.presets.registry import PRESETS
from arp.runtime.extraction_kinds import EXTRACTION_KINDS, READERS, kind_of, kinds_overview, schema_for

ARP = Path(__file__).parents[1] / "arp"
NULLS = ("version", "fields", "open_entries", "template_complete", "schema_name")


def test_the_list_has_32_kinds_in_order():
    kinds = [k.kind for k in EXTRACTION_KINDS]
    assert len(kinds) == len(set(kinds)) == 32 and kinds[:18] == [k.kind for k in EXTRACTION_KINDS if k.schema_id in PRESETS]
    assert kinds[-1] == "theme_activity_values" and kind_of("theme_activity_values").owner == "theme-lab"
    assert {k.kind for k in EXTRACTION_KINDS if k.schema_id in PRESETS} >= {"transition_plan_indicators", "sector_kpis"}


@pytest.fixture
def registry(pg):
    return SchemaRegistry(pg)


@pytest.mark.usefixtures("pg")
def test_ac2_an_empty_register_gives_32_entries_without_versions(registry):
    rows = kinds_overview(registry)
    assert len(rows) == 32 and all(row[key] is None for row in rows for key in NULLS)


@pytest.mark.usefixtures("pg")
def test_ac3_the_command_prints_a_header_and_one_line_per_kind(pg):
    result = CliRunner().invoke(extract_app, ["kinds"])
    lines = result.stdout.splitlines()
    assert result.exit_code == 0 and lines[0] == "KIND  SCHEMA  VERSION  FIELDS  OPEN" and len(lines) == 33
    assert lines[-1] == "theme_activity_values  -  -  -  -"


def test_ac4_every_module_that_reads_with_a_structured_model_is_listed():
    found = set()
    for path in ARP.rglob("*.py"):
        rel = path.relative_to(ARP).as_posix()
        if not rel.startswith(("llm/", "platform/", "api/routers/")) and "complete_structured(" in path.read_text():
            found.add(rel)
    assert found == set(READERS)
    kinds = {k.kind for k in EXTRACTION_KINDS}
    for module, (kind, reason) in READERS.items():
        assert (kind in kinds and reason == "") or (kind is None and reason), module


@pytest.mark.usefixtures("pg")
def test_ac52_a_released_version_is_the_one_read_else_the_built_schema(registry):
    built = PRESETS["sch_company_profile"]()
    assert schema_for("company_profile", registry).fields == built.fields
    registry.release_builtin(built.model_copy(update={"description": "released"}), released_by="test")
    assert schema_for("company_profile", registry).description == "released"
    assert schema_for("company_link_type", registry).schema_id == "sch_company_link_type"  # nothing released: the schema its module builds
    with pytest.raises(LookupError):
        schema_for("theme_activity_values", registry)  # the Theme Lab owns it: no schema id here
