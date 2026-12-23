"""What a green bond report says about its proceeds and their effect: 12 fields, `sch_green_bond_report` (spec
argus-project-screens, slice 6). ARP stores values per company, so they cover all green bonds the report is about."""

from __future__ import annotations

from arp.presets.transition_numbers import field
from arp.schemas.datapoints import DataPointSchema, FieldDefinition

SCHEMA_ID = "sch_green_bond_report"

_SCOPE = (
    " The figure covers the green bonds the report is about, together. If the report also states figures per bond, use the total. "
    "Never use figures of social or conventional bonds, or of the company as a whole."
)
_ZERO = " If the report splits the whole allocated amount by use and does not name this one, the value is zero: cite that split."


def _use(field_id: str, name: str, what: str, keywords: list[str]) -> FieldDefinition:
    return field(field_id, name, "currency", f"Part of the allocated green bond proceeds that went to {what}.{_SCOPE}{_ZERO}",
                 keywords=["use of proceeds", "allocation by category", *keywords])


def build_green_bond_report_schema() -> DataPointSchema:
    uses = [
        _use("gb_use_renewable_energy", "Used for renewable energy", "renewable energy: wind, solar, hydro and other plants, and their storage",
             ["renewable energy", "wind", "solar"]),
        _use("gb_use_power_grids", "Used for power grids", "electricity transmission and distribution grids", ["electricity grid", "transmission", "distribution network"]),
        _use("gb_use_green_buildings", "Used for green buildings", "the construction, purchase or renovation of energy-efficient buildings",
             ["green buildings", "energy-efficient buildings", "renovation"]),
        _use("gb_use_clean_transport", "Used for clean transport", "low-carbon transport: rail, electric vehicles, charging stations, clean shipping",
             ["clean transportation", "electric vehicles", "rail"]),
        _use("gb_use_other", "Other uses", "every use other than renewable energy, power grids, green buildings and clean transport, added up",
             ["energy efficiency", "water management", "pollution prevention"]),
    ]
    fields = [
        field("gb_issue_size", "Issue size", "currency", f"Total amount issued, or the net proceeds where only these are stated.{_SCOPE}",
              keywords=["issue size", "principal amount", "net proceeds", "total amount issued"]),
        field("gb_allocated_amount", "Allocated amount", "currency", f"Proceeds allocated to eligible green projects by the end of the reporting period, in total since issue.{_SCOPE}",
              le_of=["gb_issue_size"], sum_of=[u.field_id for u in uses], sum_partial=True, keywords=["allocated proceeds", "allocation report", "amount allocated"]),
        *uses,
        field("gb_unallocated_amount", "Unallocated amount", "currency", f"Proceeds not yet allocated at the end of the reporting period.{_SCOPE}",
              keywords=["unallocated proceeds", "balance of unallocated proceeds"]),
        field("gb_refinancing_share", "Share of refinancing", "%", f"Share of the allocated proceeds that refinanced existing projects rather than new ones.{_SCOPE}",
              rng=(0, 100), keywords=["refinancing", "share of refinancing", "new financing"]),
        field("gb_avoided_co2", "Avoided CO₂ per year", "number", f"Greenhouse gas emissions the financed projects avoid or reduce per year, as the report states them.{_SCOPE}",
              unit="tCO2e", keywords=["avoided emissions", "GHG emissions avoided", "CO2 savings", "impact report"], not_to_use="Emissions avoided over the whole life of the projects."),
        field("gb_installed_capacity", "Installed capacity", "number", f"Renewable energy capacity of the financed projects.{_SCOPE}", unit="MW",
              keywords=["installed capacity", "MW", "renewable capacity"], not_to_use="Capacity of projects the bonds did not finance."),
        field("gb_impact_method", "How the avoided CO₂ is calculated", "text",
              "The method behind the avoided emissions in a few words: the baseline or grid factor used, and whether the issuer counts the whole project or only its financed share.",
              keywords=["methodology", "baseline", "grid emission factor", "pro rata"]),
    ]
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Green bond report",
        description="Use of proceeds and impact of a company's green bonds, from its allocation and impact reports; one value per fiscal year.",
        fields=fields,
    )
