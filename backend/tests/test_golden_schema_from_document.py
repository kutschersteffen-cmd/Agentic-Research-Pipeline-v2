"""The `arp golden-set schema-from-document` command, with a stand-in model (spec schema-from-document, AC-40, AC-41)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from arp.cli import golden_set
from arp.cli.golden_set import golden_set_app
from arp.extraction.schema_from_document import ProposedField, WindowFields
from arp.platform.llm.base import LLMUsage

# case -> (name, description, quote) of what a good model proposes, quotes copied from the excerpt pages
ANSWERS = {
    "eu_taxonomy_4_1_4_3": [
        ("Solar PV electricity", "The activity generates electricity using solar PV technology.", "The activity generates electricity using solar PV technology."),
        ("Wind electricity", "The activity generates electricity from wind power.", "The activity generates electricity from wind power."),
        ("Climate adaptation", "Climate change adaptation: Appendix A.", "The activity complies with the criteria set out in Appendix A to this Annex."),
        ("Durable equipment", "High durability and recyclability.", "uses equipment and components of high durability and recyclability"),
        ("Offshore noise", "Descriptor 11 (Noise/Energy).", "Descriptor 11 (Noise/Energy)"),
        ("Offshore seabed", "Seabed integrity.", "Descriptors 1 (biodiversity) and 6 (seabed inte"),
    ],
    "esrs_e1_1_to_4": [
        ("Transition plan", "transition plan", "The undertaking shall disclose its transition plan for climate change mitigatio"),
        ("Plan approval", "approved by the bodies", "whether the transition plan is approved by the administrative, management and supervisory bodies"),
        ("Locked-in emissions", "locked-in GHG emissions", "a qualitative assessment of the potential locked-in GHG emissions"),
        ("Benchmarks", "EU Paris-aligned Benchmarks", "whether or not the undertaking is excluded from the EU Paris-aligned Benchmarks"),
        ("Policies", "policies for mitigation", "The undertaking shall describe its policies adopted to manage its material impacts"),
        ("Actions", "actions and resources", "The undertaking shall disclose its climate change mitigation and adaptation actions and the resources"),
        ("Targets", "targets set", "The undertaking shall disclose the climate-related targets it has set."),
        ("Base year", "base year and baseline", "the undertaking shall disclose its current base year and baseline value"),
    ],
}


class Model:
    def __init__(self, answers):
        self.answers = answers

    async def complete_structured(self, *, system, prompt, output_model, **_):
        fields = [ProposedField(name=n, description=d, data_type="boolean", extraction_instructions="i", quote=q) for n, d, q in self.answers]
        return WindowFields(fields=fields), LLMUsage()


def run(case, answers, monkeypatch):
    monkeypatch.setattr(golden_set, "build_llm_client", lambda settings: Model(answers))
    return CliRunner().invoke(golden_set_app, ["schema-from-document", "--case", case])


@pytest.mark.parametrize("case", sorted(ANSWERS))
def test_a_good_draft_passes_the_case(case, monkeypatch):
    result = run(case, ANSWERS[case], monkeypatch)
    assert result.exit_code == 0, result.output
    assert "MISSED" not in result.output and "recall=1.00 unverified_quotes=0 only_on_excluded_pages=0" in result.output


@pytest.mark.parametrize("case", sorted(ANSWERS))
def test_a_draft_that_misses_fields_fails_the_case(case, monkeypatch):
    result = run(case, ANSWERS[case][:2], monkeypatch)
    assert result.exit_code == 1 and "MISSED" in result.output


def test_a_field_resting_only_on_an_excluded_page_fails_the_case(monkeypatch):
    objective = ("Objective", "The objective of this Standard.", "The objective of this Standard is to specify Disclosure Requirements")
    result = run("esrs_e1_1_to_4", [*ANSWERS["esrs_e1_1_to_4"], objective], monkeypatch)
    assert result.exit_code == 1 and "only_on_excluded_pages=1" in result.output
