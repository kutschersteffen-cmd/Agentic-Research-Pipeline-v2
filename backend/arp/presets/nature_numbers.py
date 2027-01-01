"""Nature figures of a company: sites in sensitive areas, land, water, emissions to air and water, waste, revenue at risk
and fines, and the list of its nature targets (31 fields, `sch_nature_numbers`, spec nine-fact-schemas). The TNFD catalogue of yes/no indicators stays as
it is."""

from __future__ import annotations

from arp.presets.fact_vocabulary import build_nature_goals
from arp.presets.transition_numbers import field
from arp.schemas.datapoints import DataPointSchema

SCHEMA_ID = "sch_nature_numbers"


def build_nature_numbers_schema() -> DataPointSchema:
    goals = build_nature_goals()
    fields = [
        field("na_sites_total", "Own sites", "count", "Number of sites the company owns, leases or operates, as the report counts them.", keywords=["number of sites", "operating sites", "locations"]),
        field("na_sites_sensitive", "Sites in or near sensitive areas", "count", "Number of own sites in or near areas sensitive for biodiversity, as the company defines them.",
              part_of="na_sites_total", keywords=["biodiversity-sensitive areas", "protected areas", "sites near key biodiversity areas"], not_to_use="Sites of suppliers."),
        field("na_sensitive_distance_km", "Distance the company counts as near", "number", "Distance in km within which the company counts a site as near a sensitive area.", unit="km", keywords=["within 5 km", "proximity", "near protected areas"]),
        field("na_area_total", "Area of own sites", "number", "Land area of own sites.", unit="m2", keywords=["land area", "site area", "hectares"]),
        field("na_area_sensitive", "Area in or near sensitive areas", "number", "Land area of own sites in or near sensitive areas.", unit="m2", part_of="na_area_total", keywords=["area in sensitive areas", "hectares in protected areas"]),
        field("na_land_converted", "Natural land converted in the year", "number", "Natural land the company converted to other use in the year.", unit="m2", keywords=["land conversion", "land-use change", "habitat conversion"]),
        field("na_land_restored", "Land restored in the year", "number", "Land the company restored or rehabilitated in the year.", unit="m2", keywords=["land restored", "rehabilitated land", "restoration"], not_to_use="Land set aside for future restoration."),
        field("na_water_withdrawal", "Water withdrawn", "number", "Total water withdrawn in the year, all sources.", unit="m3", keywords=["water withdrawal", "water abstraction", "total water withdrawn"]),
        field("na_water_discharge", "Water discharged", "number", "Total water discharged in the year.", unit="m3", keywords=["water discharge", "effluent", "water returned"]),
        field("na_water_consumption", "Water consumed", "number", "Water consumed in the year: withdrawn and not returned.", unit="m3",
              keywords=["water consumption", "water consumed"],
              rules=[{"kind": "computed", "rule_id": "na_water_consumption_r1", "formula": "difference", "inputs": ["na_water_withdrawal", "na_water_discharge"], "skip_missing": True, "tolerance_pct": 5}]),
        field("na_water_withdrawal_stress", "Withdrawn in areas of water stress", "number", "Water withdrawn in areas the report calls areas of high or extremely high water stress.", unit="m3", part_of="na_water_withdrawal",
              keywords=["water stress", "water-stressed areas", "high baseline water stress"], not_to_use="Areas of medium stress."),
        field("na_water_stress_share_pct", "Share withdrawn in water stress", "%", "Share of the water withdrawn that comes from areas of water stress.", rng=(0, 100),
              computed={"formula": "ratio_pct", "inputs": ["na_water_withdrawal_stress", "na_water_withdrawal"]}),
        field("na_nox_t", "Nitrogen oxides to air", "number", "Nitrogen oxides (NOx) emitted to air in the year.", unit="t", keywords=["NOx", "nitrogen oxides"]),
        field("na_sox_t", "Sulphur oxides to air", "number", "Sulphur oxides (SOx) emitted to air in the year.", unit="t", keywords=["SOx", "sulphur dioxide", "SO2"]),
        field("na_pm_t", "Particulate matter to air", "number", "Particulate matter emitted to air in the year.", unit="t", keywords=["particulate matter", "PM10", "dust"]),
        field("na_nitrogen_water_t", "Nitrogen to water", "number", "Nitrogen emitted to water in the year.", unit="t", keywords=["nitrogen to water", "total nitrogen", "nutrient discharge"]),
        field("na_phosphorus_water_t", "Phosphorus to water", "number", "Phosphorus emitted to water in the year.", unit="t", keywords=["phosphorus to water", "total phosphorus"]),
        field("na_waste_total_t", "Waste", "number", "Total waste generated in the year.", unit="t", sum_of=["na_waste_recovered_t", "na_waste_disposed_t"], sum_partial=True, sum_tolerance=0.02,
              keywords=["total waste", "waste generated"]),
        field("na_waste_recovered_t", "Waste recovered or recycled", "number", "Waste that was recovered, recycled or reused in the year.", unit="t", keywords=["waste recycled", "recovered waste", "diverted from disposal"]),
        field("na_waste_disposed_t", "Waste disposed of", "number", "Waste that was incinerated without recovery, landfilled or otherwise disposed of in the year.", unit="t", keywords=["waste to landfill", "waste disposed", "incineration"]),
        field("na_waste_hazardous_t", "Hazardous waste", "number", "Hazardous waste generated in the year.", unit="t", part_of="na_waste_total_t", keywords=["hazardous waste"]),
        field("na_revenue_at_risk", "Revenue exposed to nature risks", "currency", "Revenue the company states is exposed to nature-related risks.", part_of="na_revenue",
              keywords=["revenue at risk", "nature-related financial risk", "exposed revenue"], not_to_use="Climate-only exposure."),
        field("na_revenue", "Group revenue", "currency", "Total revenue (turnover) of the group for the year.", keywords=["revenue", "net sales", "turnover"],
              not_to_use="A segment, a country, a single project."),
        field("na_capex_nature", "Capex for nature", "currency", "Capital expenditure the report prints for the protection or restoration of nature.",
              keywords=["nature restoration investment", "biodiversity investment", "nature capex"], not_to_use="Water, waste or climate investment that is not called nature."),
        field("na_fines", "Fines for environmental breaches", "currency", "Fines and penalties paid for environmental breaches in the year.", keywords=["environmental fines", "penalties", "non-compliance"]),
        field("na_dcf_pct", "Deforestation-free share of risk commodities", "%", "The printed deforestation-free share for all forest-risk commodities together.",
              rng=(0, 100), keywords=["deforestation-free", "no deforestation", "forest-risk commodities"], not_to_use="A share for one commodity only."),
        field("na_tnfd_aligned", "Reports in line with TNFD", "bool", "Whether the company states that it reports in line with the TNFD recommendations.", keywords=["TNFD", "nature-related disclosures"],
              not_to_use="A statement that the company supports TNFD or is an adopter without a report under it."),
    ]
    return DataPointSchema(
        schema_id=SCHEMA_ID, name="Nature numbers",
        description="Sites, land, water, emissions to air and water, waste, revenue at risk and fines of a company; one value per fiscal year.",
        fields=[*fields, *goals.fields], object_types=goals.object_types,
    )
