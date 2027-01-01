"""What `template_fill.py` cannot work out from a field's id and name: decisions made by reading all 1,000 fields against real reports
(spec schema-per-extraction, "Read against reports"). Texts are sent to the model that reads; rules are checked by code on its answer."""

from __future__ import annotations


def _each(ids: str, value: object) -> dict[str, object]:
    return dict.fromkeys(ids.split(), value)


# --- Which value -----------------------------------------------------------------------------------------------------------------------
# A plan and a fact both count; a field beside it, or the text of the entry, says which one it is.
KINDS: dict[str, str] = {
    **_each("""fc_project_capex fc_project_abatement_t fc_project_start_year ts_start ts_end ts_amount ts_amount_low ts_amount_high iv_from
        xs_from_year vs_combustion_end_year cu_start_year cu_rate_pct cu_capacity nt_amount sc_temperature sc_horizon mt_flaring_end_year
        fp_component_cap_pct_of_target fp_component_target_pct_of_base fp_component_performance_years fp_component_vesting_years
        fp_component_max_pct_of_base fp_component_deferred_pct fp_component_holding_years fp_component_esg_weight_pct fp_metric_group_weight_pct
        fp_metric_weight_in_group_pct fp_metric_group_measures fp_metric_threshold_value fp_metric_target_value fp_metric_maximum_value
        fp_metric_goal_year fp_exec_target_total fp_exec_target_short_term fp_exec_target_long_term fp_exec_target_short_term_share_pct
        fp_exec_target_long_term_share_pct fp_exec_maximum_total fp_exec_ownership_required fp_component_terms_year fp_safeguard_limit_multiple
        fp_safeguard_reach_years fp_safeguard_build_up_years fp_safeguard_after_leaving_years fp_metric_weight_pct fp_metric_multiplier_min fp_metric_multiplier_max ta_action_year ta_action_ghg_saving
        ta_action_capex_needed ta_action_capex_allocated ta_assumed_carbon_price ta_assumed_h2_cost gbf_avoided_co2 gbf_capacity gbf_generation gbf_heat_generation
        gbf_energy_savings lv_abatement_t lv_target_share_pct cr_amount cr_amount_low cr_amount_high ec_amount ns_amount au_amount fe_share_pct
        sk_steel_hydrogen_capacity_t cm_dcf_cutoff_year sk_food_deforestation_cutoff_year sk_fin_sector_targets aim_year px_target_bonus px_target_long_term
        act_year act_saving act_capex_needed act_capex_approved""", "either"),
    "hc_guidance": "target",
    **_each("fp_exec_planned_base_salary fp_exec_planned_target_total fp_exec_planned_short_term fp_exec_planned_long_term", "target"),
    **_each("ta_target_base_emissions cg_base_emissions", "base_year"),
    **_each("cg_reduction_pct po_share_pct po_year", "target"),
    "cg_set_year": "actual",
    "tp_year": "actual", "fo_growth": "actual", "px_severance_control": "actual",
}

# --- What does not count: these sentences stand in place of the general one ------------------------------------------------------------
_NO_SITE = "A figure for one business, site or country only."
_YEAR_OF_ANOTHER_TARGET = "The base year of another target. The year in which the target is to be reached."
NOT_COUNTED: dict[str, str] = {
    **_each("fc_target_base_year ct_base_year nx_base_year ta_target_base_year tn_near_base_year", _YEAR_OF_ANOTHER_TARGET),
    "ct_achieved_base_year": "The base year of another target.",
    "cg_base_year": "The year in which the target is to be reached.",
    "cg_target_year": "The target year of another target.",
    "cg_set_year": "A year in which the target is to be reached.",
    **_each("cg_reduction_pct cg_base_emissions", "A figure of another target. The emissions of the latest year."),
    "nt_base_year": "The year in which the target is to be reached.",
    "nt_value": "A figure of another target.",
    "na_water_withdrawal_stress": "Total withdrawal. A target, a plan or a forecast for a later year. A figure without a stated year.",
    "ta_target_base_emissions": "The emissions of the latest year. The base-year emissions of a target with other scopes.",
    **_each("ta_action_year ta_action_ghg_saving ta_action_capex_needed ta_action_capex_allocated act_year act_saving act_capex_needed act_capex_approved",
            "A figure for the whole plan or for another action."),
    **_each("ta_phaseout_year ta_phaseout_share_pct po_year po_share_pct", "A figure for another activity. A cut in emissions."),
    **_each("ta_assumed_carbon_price ta_assumed_h2_cost", "A market price or a cost of the year, such as the average price of emission allowances."),
    "sk_steel_hydrogen_capacity_t": _NO_SITE,
    "sk_food_deforestation_cutoff_year": "The year of publication.",
    "sk_fin_sector_targets": "The number of sectors the company lends to.",
    "hc_guidance": "A figure for the reporting year or an earlier year.",
    "lv_target_share_pct": "A share of another target.",
    "tp_year": "The year of the target.",
    "fo_growth": "A growth in percent against the year before.",
    "seg_revenue_group": "The figure for one segment, business or country only. A target, a plan or a forecast for a later year.",
    "seg_revenue_other": "The revenue of a segment. The revenue of the whole group.",
    **_each("""gb_issue_size gb_allocated_amount gb_unallocated_amount gb_use_renewable_energy gb_use_power_grids gb_use_green_buildings
        gb_use_clean_transport gb_use_other gb_avoided_co2 gb_installed_capacity gb_refinancing_share""",
            "A figure for the whole company or its whole portfolio. A target, a plan or a forecast for a later year."),
    **_each("""gbf_use_amount gbf_use_eligible_amount gbf_use_share gbf_region_amount gbf_region_eligible_amount gbf_region_share ct_coverage_pct ct_current_value gb_climate_updates gb_nature_updates
        lo_reviewed lo_misaligned na_coverage_pct cu_captured""", "A target, a plan or a forecast for a later year."),
    **_each("ct_current_year nx_current_year", "The year in which the target is to be reached."),
    "ec_year": "The year of the report, when the amount belongs to another year.",
    **_each("na_sensitive_distance_km tn_near_coverage_pct", _NO_SITE),
    **_each("fp_component_max_pct_of_base fp_component_deferred_pct fp_component_holding_years fp_component_esg_weight_pct fp_component_terms_year", "A term of another pay component."),
    **_each("""fp_metric_group_weight_pct fp_metric_weight_in_group_pct fp_metric_group_measures fp_metric_threshold_value fp_metric_target_value
        fp_metric_maximum_value fp_metric_result_value fp_metric_multiplier_applied
        fp_metric_achievement_pct fp_metric_goal_year""",
            "A figure of another measure, another plan or another tranche."),
    **_each("""fp_exec_long_term_granted fp_exec_long_term_realised fp_exec_total_pay fp_exec_base_salary fp_exec_benefits fp_exec_pension fp_exec_fixed_total fp_exec_short_term fp_exec_long_term
        fp_exec_share_awards fp_exec_option_awards fp_exec_one_off fp_exec_variable_total fp_exec_actually_paid fp_exec_severance""",
            "A figure of another person or another year. A share of total pay in percent."),
    **_each("""fp_exec_target_total fp_exec_target_short_term fp_exec_target_long_term fp_exec_maximum_total fp_exec_planned_base_salary
        fp_exec_planned_target_total fp_exec_planned_short_term fp_exec_planned_long_term""", "A figure of another person or another year."),
    **_each("fp_exec_target_short_term_share_pct fp_exec_target_long_term_share_pct", "A figure of another year."),
    **_each("fp_exec_ownership_required fp_safeguard_limit_multiple", "A figure for non-executive directors."),
    **_each("fp_gov_pay_ratio fp_gov_median_pay fp_gov_vote_support_pct", "A figure of another year."),
    "fp_gov_changes_planned": "A statement about another company of the group.",
    "fp_gov_vote_year": "The year the vote was about, when it differs.",
    **_each("ta_operates_eu ta_operates_us ta_operates_cn tc_new_unabated_coal tc_new_blast_furnace tc_new_oil_gas_project tr_new_oil_gas",
            "A statement about a supplier, a customer or a company outside the group."),
    "ai_revenue": "A target, a plan or a forecast for a later year.",
    "aim_year": "A year of another measure.",
    "px_auditor_since": "The year of the statement.",
    **_each("""px_women_pct px_women_count px_severance_termination px_severance_control px_target_bonus px_target_long_term px_top_supplement
        px_top_supplement_total px_peer_percentile px_min_vesting_years""", "A figure of an earlier year."),
    **_each("pxd_mandates pxd_attendance_pct pxd_since", "A figure of another person."),
    **_each("""pxd_independent pxd_executive pxd_attended_75 pxd_board_chair pxd_nomination_chair pxd_pay_chair pxd_audit_member""",
            "A statement about another person."),
    "air_material": "A statement about another risk.",
}

# --- Whose value, and in percent of what -----------------------------------------------------------------------------------------------
_BONDS = {"whose": "part", "part": "the green bonds the report covers", "part_words": ["green bond", "green bonds", "green financing", "proceeds"]}
_ACTION = {"whose": "part", "part": "the action this entry is about", "part_words": ["action", "measure", "project", "plant", "programme"]}
_PHASED = {"whose": "part", "part": "the activity phased out", "part_words": ["phase-out", "phase out", "exit", "closure"]}
_TIMING = {"distinguish": {"timing": ["expected", "measured"]}}  # the entry has no field of its own that says it
KEYS: dict[str, dict] = {
    **_each("cr_amount cr_amount_low cr_amount_high nt_amount", _TIMING),
    **_each("""gb_issue_size gb_allocated_amount gb_unallocated_amount gb_use_renewable_energy gb_use_power_grids gb_use_green_buildings
        gb_use_clean_transport gb_use_other gb_avoided_co2 gb_installed_capacity gb_refinancing_share gb_impact_method""", _BONDS),
    **_each("ta_action_year ta_action_ghg_saving ta_action_capex_needed ta_action_capex_allocated", _ACTION),
    **_each("ta_phaseout_year ta_phaseout_share_pct", _PHASED),
    **_each("ta_assumed_carbon_price ta_assumed_h2_cost", {"whose": "either"}),
    "seg_revenue_other": {"whose": "part", "part": "consolidation, elimination and other", "part_words": ["consolidation", "elimination", "other", "reconciliation"]},
    **_each("fp_component_max_pct_of_base", {"measured_against": "base salary"}),
    "fp_component_deferred_pct": {"measured_against": "the award for the year"},
    **_each("fp_component_esg_weight_pct fp_metric_weight_pct fp_metric_group_weight_pct", {"measured_against": "all measures of the pay plan"}),
    "fp_metric_weight_in_group_pct": {"measured_against": "the group of measures it belongs to"},
    "fp_metric_achievement_pct": {"measured_against": "the payout at target"},
    **_each("fp_exec_target_short_term_share_pct fp_exec_target_long_term_share_pct", {"measured_against": "target pay"}),
    "fp_gov_vote_support_pct": {"measured_against": "the votes cast"},
    "gbf_data_coverage": {"measured_against": "the whole financed portfolio"},
    "sk_fin_coverage_pct": {"measured_against": "the whole loan and investment portfolio"},
    "ml_share_pct": {"measured_against": "the land the report states the share for (managed or sourced from)"},
    "lp_revenue_pct": {"measured_against": "total revenue"},
    "tx_eligible_pct": {"measured_against": "the total of the table line (turnover, capex or opex)"},
    "gbf_taxonomy_aligned_share": {"measured_against": "the proceeds of the bonds"},
    "gbf_taxonomy_aligned_portfolio_share": {"measured_against": "the green portfolio"},
    "wn_loss_pct": {"measured_against": "the water put into the network"},
    "fo_growth": {"measured_against": None},
    "cg_reduction_pct": {"measured_against": "the base-year emissions of the target"},
    "po_share_pct": {"measured_against": "the whole activity (capacity, production or revenue, as printed)"},
    "tr_green_capex_share_planned": {"measured_against": "total planned capex"},
    "tr_green_rnd_share": {"measured_against": "total R&D"},
    "ai_revenue": {"whose": "either"},  # a report may print it for one business line
    "px_women_pct": {"measured_against": "all directors up for election"},
    "pxd_attendance_pct": {"measured_against": "the meetings of the year"},
    "ga_share_pct": {"measured_against": "the group total of the same measure"},
}

# --- Added to what counts --------------------------------------------------------------------------------------------------------------
_COAL = ("Coal means hard coal and lignite together. If the two are printed apart and no sum is printed, leave it empty. If only one of them is "
         "printed, take it only when the report shows that the company has no other coal plants.")
_WASTE = "Hazardous and non-hazardous waste together. If the report prints only the two parts and no sum, leave it empty."
_ONE_TARGET = ("Year, base year, reduction and scopes belong to one and the same target. They may stand in different places, such as a footnote or "
               "another table, when the report ties them to it. Leave a figure empty rather than take it from another target.")
_FINANCED = "If the report gives only one figure for bonds and loans together, or only for the whole projects, leave it empty."
_AS_PRINTED = "Copy the number exactly as printed and put the scale word, such as million, only into the unit."
_ISO = "Never convert currencies: give the unit as the ISO 4217 code with the scale word separate, for example 'EUR million'."
_MONEY_ONLY = "Only a printed amount of money counts. A share, or a sentence that the company is not active there, is not an amount."
_BOND_PART = ("Only the part paid for with the bonds. Where a table shows both the eligible portfolio and the allocation, take the allocation. If the report "
              "shows only loans and bonds together, leave it empty.")
_BOND_LEVEL = ("level: bond when the figure is for one named bond, issue_year for all bonds issued in one year, portfolio for all green bonds of the "
               "issuer together.")
_BOND_PROJECTS = ("share: financed when the figure is only the part the green bonds paid for, or when the report sets it against its own amount of loans, "
                  "assets or spending; whole_project when it is the whole project although the issuer or the bonds paid for a part. timing: measured when "
                  "the projects run and the quantity behind the figure was measured in the reporting year; modelled when they run and it comes from a "
                  "model, an energy certificate or an average; expected when they are planned or being built, or for a forecast of later years; mixed when "
                  "the report puts these together. null when the report does not say it.")
_BOND_DATE = "The position at the reporting date. Bonds issued or money allocated after that date do not count."
_SAYS_WHEN = "timing: measured when the effect has already occurred or is in the books of the reporting year; expected when it lies ahead or could occur."
SAYS: dict[str, str] = {
    "fp_exec_long_term_granted": ("One printed figure, never a sum you work out. In a US summary compensation table this is the figure under 'Stock awards' or, when only options were granted, under 'Option awards': give "
                                  "it here as well, although it also counts as share or option awards. When both columns are filled, leave it empty unless a sum is printed."),
    "fp_exec_long_term_realised": "The value the report estimates for the ended awards in its table of vesting details counts too.",
    **_each("fp_safeguard_reach_years fp_safeguard_build_up_years fp_safeguard_after_leaving_years",
            "Give the unit as 'years' or 'months', also for a wording such as 'three-year'."),
    "fp_component_max_pct_of_base": "Give the unit as '%'.",
    "fp_component_recipients": "Another group counts only when it takes part in this component; that other employees got the same salary increase does not count.",
    "fp_component_deferred_pct": "The share that applies to the chief executive. If one is printed only for other executives, leave it empty.",
    "fp_metric_achievement_pct": "Not the part of the whole award that vested.",
    "fp_safeguard_kind": "A condition that lowers one bonus, for example after a serious accident, belongs to that bonus and is not a malus.",
    "fp_exec_ownership_multiple": "The holding the report measures against its guideline. 250 % of salary is 2.5.",
    "fp_exec_target_long_term": "An amount of money, for example the column 'Target ($)' of the table of awards for the year.",
    **_each("cr_amount cr_amount_low cr_amount_high nt_amount", _SAYS_WHEN),
    **_each("es_s1_t es_s2_t", "The figure of the group is the total the report itself calls its own, with whatever its stated boundary includes. A row that shows "
                               "only associates, joint ventures or other investees is an object of its own, never the group."),
    "es_s3_t": "The printed total of all reported categories; a total of only the categories inside a target is not it.",
    "es_s123_t": "Before offsets and removals.",
    "rm_amount_t": f"The amount of this one material. The total of all materials belongs only to the object for all materials together. {_AS_PRINTED}",
    "rm_recycled_t": _AS_PRINTED,
    "rm_recycled_pct": "The share within this one material.",
    **_each("na_waste_recovered_t na_waste_disposed_t", _WASTE),
    "na_waste_total_t": "The grand total, hazardous waste included. A subtotal, such as waste without excavated soil, is not it.",
    "ws_total_t": "A figure headed hazardous or non-hazardous is not the total.",
    "na_water_withdrawal": "All sources, cooling water that is passed through included. If two totals are printed, take the one that includes it.",
    "na_water_withdrawal_stress": "All operations of the group. A line under one business line belongs to that business line only.",
    "na_pm_t": "The total for all sites. A figure only for sites above a legal reporting threshold is not it.",
    **_each("sk_power_gen_coal sk_power_cap_coal", _COAL),
    "sk_power_cap_renewable": "A printed total of all renewable sources counts. Without one, leave it empty when hydro is printed only together with pumped storage.",
    "sk_power_gen_total": "If both are printed, take the fully consolidated total, not the pro-rata one.",
    "sk_power_co2_intensity": "Emissions of the own plants per net MWh. An intensity that includes purchased power is not it.",
    "pg_capacity": "Capacity at the end of the reporting year.",
    "pg_generation": "Generation of the company's own plants, net where both net and gross are printed; not electricity sold or traded.",
    **_each("act_revenue_low act_revenue_high", _MONEY_ONLY),
    "seg_nace_share_pct": "Between 0 and 100. A consolidation or elimination line has no share.",
    "seg_revenue_internal": "The consolidation or elimination column is not a segment; it belongs to the consolidation amount.",
    "seg_revenue_external": ("Revenue from customers outside the group. Where the report prints one revenue line per segment and the segments add up to group "
                             "revenue, that line is it. Leave it empty only when the printed figure includes sales to other segments."),
    "tr_green_capex_planned": f"Report each later year with a printed plan, with that year as the period. {_ISO}",
    "tr_green_capex_share_planned": "Report each later year with a printed plan, with that year as the period.",
    "tr_green_rnd": f"Spending of this one year, not an average or a sum over several years. {_ISO}",
    "tc_lowcarbon_rnd": "Spending of this one year, not an average or a sum over several years.",
    "tc_lowcarbon_capex_planned": "Low-carbon capex only, not the whole investment budget.",
    "tn_capex_transition_planned": "If the amount covers several years, keep it whole and quote the first and the last year.",
    **_each("tn_near_target_year tn_near_reduction_pct tn_near_base_year tn_near_scopes tn_near_kind tn_near_base_emissions", _ONE_TARGET),
    "tn_near_current_emissions": "The same scopes and the same method, market-based or location-based, as the base-year figure. It may stand in another table.",
    "tn_levers_reduction": "Only when the sum is for the scopes of the near-term target; quote the words that show which scopes it covers.",
    "tn_removals": "Removals take CO2 out of the air. Capturing the CO2 of the company's own plants is a reduction, not a removal.",
    "tn_assurance": "What counts is whether the emissions figures are part of the assured report.",
    **_each("tp_h_target_pct tp_h_target_year", "Year and percentage come from the same target. If two absolute targets have the same year, take the one for Scope 1 and 2."),
    **_each("tp_h_scope1_intensity tp_h_scope2_intensity tp_h_scope3_intensity", "A printed intensity only; never divide emissions by revenue or output yourself."),
    **_each("ta_target_pct ta_target_year ta_target_base_year ta_target_scope", _ONE_TARGET),
    "ta_target_base_emissions": "Give the unit with its scale word, for example MtCO2e.",
    "ta_action_ghg_saving": "The saving per year once the action is in effect. A percentage keeps the unit %.",
    "ct_target_value": "The level to be reached, not the amount by which emissions are to fall.",
    **_each("ct_base_value ct_current_value", "The same scopes and boundary as the target, in the unit the report prints the level in; the target itself may be a percentage."),
    "ct_achieved_pct": "The base year and the scopes must be those of this target.",
    "fp_component_cap_pct_of_target": "Only when it is stated against the target award. A maximum in percent of base salary is left empty, never recalculated. A multiple, such as two times target, is 200 with the unit %.",
    "fp_metric_weight_pct": "If the weight is printed only for a group of measures, leave it empty for the single measure. "
                            "When the weights are stated in percent of salary, as with an award of 200 % of salary, give the unit as '% of salary'.",
    "gbf_use_amount": f"{_BOND_LEVEL} {_BOND_PART}",
    **_each("gbf_use_eligible_amount gbf_region_amount gbf_region_eligible_amount gbf_taxonomy_aligned_share gbf_taxonomy_aligned_portfolio_share", _BOND_LEVEL),
    **_each("gbf_generation gbf_heat_generation", f"{_BOND_LEVEL} {_BOND_PROJECTS}"),
    **_each("gb_use_renewable_energy gb_use_power_grids gb_use_green_buildings gb_use_clean_transport gb_use_other", _BOND_PART),
    "gbf_allocated": _BOND_DATE,
    **_each("gbf_net_proceeds gbf_issued_amount", f"{_BOND_LEVEL} {_BOND_DATE}"),
    "gb_avoided_co2": f"Only the part that the bonds financed. Savings by products of the company count only when the bonds financed them. {_FINANCED}",
    "gb_installed_capacity": f"Only the part that the bonds financed. {_FINANCED}",
    "gbf_avoided_co2": "Savings by products of the company count only when the bonds financed them.",
    "gb_unallocated_amount": "As printed, or zero when the report says that all proceeds are allocated. Never work it out.",
    **_each("gb_climate_updates gb_nature_updates", "A printed number or frequency; never the number of all meetings, and no number for a word such as regularly."),
    "cp_employees": "In this order: headcount at year end, average headcount, full-time equivalents at year end, average full-time equivalents.",
    "fc_scope1_t": "Net only when the row itself says so. Biogenic CO2 is not included.",
    "sk_cement_captured_t": "CO2 captured for use without permanent storage does not count.",
    "en_total_mwh": "Energy the company consumes. Fuels used as raw material and energy it sells do not count.",
    "en_renewable_mwh": "Energy the company consumes, not energy it generates and sells.",
    "wn_loss_pct": "Leakage and water losses count. If only non-revenue water is printed, leave it empty.",
    "ns_amount": "A comparison figure belongs to its own year, never to the report year.",
    "sk_auto_fleet_co2_eu": "New cars sold in the European Union.",
    # each proxy field is also read on its own, so it names what "that" and "those" point to
    "px_results_printed": "The goals are those of the last completed incentive plans.",
    "px_discretion_reason": "The change is a payout the committee changed by its own decision.",
    "px_proposal_done": "The proposal is a shareholder proposal that won a majority at the previous meeting.",
    "px_unvested_count": "The minimum is the company shares executives must hold.",
    "px_top_supplement_total": "The director is the non-executive director with the highest committee or chair fee.",
}

# --- Added to what does not count ------------------------------------------------------------------------------------------------------
NOT_EITHER: dict[str, str] = {}

# --- Reworded, in the question and in what counts: (fields, or None for all; old; new) -------------------------------------------------
_GROUP_LEVEL = " Use the group level as consolidated in the report: a figure for a part of the group is not a value for the group."
_ACHIEVED = ("Unless the definition asks for a stated plan, target or order, report only figures the company states as achieved, never a target, plan or "
             "forecast.")
REWORDED: list[tuple[set[str] | None, str, str]] = [
    ({i for i, keys in KEYS.items() if keys is _BONDS}, _GROUP_LEVEL, ""),
    ({"sk_steel_hydrogen_capacity_t", "sk_food_deforestation_cutoff_year"}, _ACHIEVED, "Report the figure as stated; decided or pledged counts."),
    ({"fp_component_cap_pct_of_target"}, " for such a share, and as printed for a share of anything else", ""),
    (None, "; an absolute target goes before an intensity target.",
     ". A target for Scope 1 and 2 together goes before every other, also when it is an intensity target; among several of them an absolute target goes "
     "before an intensity target."),
]

# --- Check rules -----------------------------------------------------------------------------------------------------------------------
# Kind 1, each value: no company comes near these amounts in the unit, so a value above them was scaled twice.
LARGEST = {"tCO2e": 2e10, "t": 2e10, "MWh": 2e10, "m3": 1e12, "m2": 1e13, "MW": 1e6, "years": 100.0, "count": 1e10, "1": 1e10, "boe/d": 1e8, "boe": 1e12}
LARGEST_AMOUNT = 1e15  # in any currency: also yen, won and rupiah
YEARS = {"min_value": 1900.0, "max_value": 2100.0}
YEAR_FIELDS = set(["tp_h_target_year", "ta_action_year", "ta_target_year", "ta_target_base_year", "ta_target_set_year", "ta_phaseout_year", "ts_start", "ts_end", "iv_from", "sc_horizon"])

# Kind 2, values against each other, as settings of `CheckConfig`.
CHECKS: dict[str, dict] = {
    "tc_lowcarbon_capex_share_pct": {"ratio_of": ["tc_lowcarbon_capex", "tc_capex_total"]},
    "tc_lowcarbon_capex_share_pct_planned": {"ratio_of": ["tc_lowcarbon_capex_planned", "tc_capex_total_planned"]},
    "tr_green_capex_planned": {"part_of": "tc_capex_total_planned"},
    "tr_green_capex_share_planned": {"ratio_of": ["tr_green_capex_planned", "tc_capex_total_planned"]},
    "tr_green_rnd": {"part_of": "tc_rnd_total"},
    "tr_green_rnd_share": {"ratio_of": ["tr_green_rnd", "tc_rnd_total"]},
    "sk_cement_clinker_t": {"le_of": ["sk_cement_cementitious_t"]},
    "seg_revenue_external": {"le_of": ["seg_revenue_group"]},
    "act_revenue_high": {"le_of": ["seg_revenue_group"]},
    "fp_component_cap_pct_of_target": {"min_value": 100.0},
    "fc_scope1_intensity": {"non_negative": False, "min_value": 0.0, "max_value": 1.5,
                            "unit_texts": {f"kg {g}CO2/t cementitious{m}": "kg CO2/t" for g in ("", "net ", "gross ") for m in ("", " material")}},
    **_each("seg_revenue_other seg_revenue_internal cx_net_of_disposals",
            {"non_negative": False, "min_value": -LARGEST_AMOUNT, "max_value": LARGEST_AMOUNT}),
    # The goal of a pay measure is an amount of money, a rate or a quantity. "%" says that a percentage is as good as any other number there, and a
    # lone "m" stays unclear (metres), so the million is named with its currency.
    **_each("fp_metric_threshold_value fp_metric_target_value fp_metric_maximum_value fp_metric_result_value",
            {"unit_texts": {"%": "%", **{f"{c}{gap}m": f"{c} million" for c in ("€", "£", "EUR", "GBP", "CHF", "SEK", "NOK", "DKK") for gap in ("", " ")}}}),
    **_each("fp_component_target_pct_of_base fp_component_max_pct_of_base",
            {"unit_texts": {f"% of {word}salary": "%" for word in ("", "base ", "basic ", "annual ", "annual base ", "fixed annual ")}}),
    "sc_temperature": {"max_value": 10.0},
    **_each("fc_scope1_t fc_scope2_t fc_scope3_t", {"unit_texts": {"Mt": "MtCO2e", "t": "tCO2e"}}),
}


# Kind 2 as formulas. The holder is the field most likely to be wrong when the formula is broken, seldom the total: (holder, formula, condition, values that keep it, values that break it).
def _less(small: str, large: str, spare: str = "") -> tuple:
    return small, f"[{small}] <= {spare}[{large}]", None, {small: 40, large: 50}, {small: 60, large: 50}


def _order(earlier: str, later: str) -> tuple:
    return earlier, f"[{earlier}] < [{later}]", None, {earlier: 2020, later: 2030}, {earlier: 2030, later: 2020}


FORMULAS: list[tuple] = [
    _order("fc_target_base_year", "fc_target_year"), _order("tn_near_base_year", "tn_near_target_year"), _order("nt_base_year", "nt_target_year"),
    _order("ta_target_base_year", "ta_target_year"), _order("ta_target_set_year", "ta_target_year"),
    _order("cg_base_year", "cg_target_year"), _order("cg_set_year", "cg_target_year"), _less("act_capex_approved", "act_capex_needed", "1.05 * "),
    _less("act_revenue_low", "act_revenue_high"), _less("fc_clinker_t", "fc_cementitious_t", "1.05 * "), _less("fp_exec_base_salary", "fp_exec_total_pay"),
    _less("fp_component_payout_pct_of_target", "fp_component_cap_pct_of_target"), _less("fp_metric_multiplier_min", "fp_metric_multiplier_max"),
    _less("fp_component_performance_years", "fp_component_vesting_years"),
    _less("gbf_allocated", "gbf_net_proceeds", "1.02 * "), _less("gbf_allocated", "gbf_eligible_assets", "1.02 * "),
    _less("en_fossil_mwh", "en_total_mwh", "1.01 * "), _less("ws_nonhazardous_t", "ws_total_t", "1.01 * "), _less("tx_aligned", "tx_total"),
    _less("tx_eligible_only_pct", "tx_eligible_pct"), _less("wa_consumption_stress_m3", "wa_withdrawal_stress_m3"),
    _less("tn_levers_reduction", "tn_near_base_emissions"),
    *[_less(use, "gb_allocated_amount", "1.01 * ") for use in
      ("gb_use_renewable_energy", "gb_use_power_grids", "gb_use_green_buildings", "gb_use_clean_transport", "gb_use_other")],
    _less("ta_action_capex_allocated", "ta_action_capex_needed", "1.05 * "),
    ("ct_target_value", "[ct_target_value] < [ct_base_value]", '[ct_kind] = "absolute" or [ct_kind] = "intensity"',
     {"ct_target_value": 40, "ct_base_value": 90, "ct_kind": "absolute"}, {"ct_target_value": 90, "ct_base_value": 40, "ct_kind": "absolute"}),
    ("nx_current_year", "[nx_base_year] <= [nx_current_year]", None,
     {"nx_base_year": 2020, "nx_current_year": 2025}, {"nx_base_year": 2020, "nx_current_year": 2015}),
    ("gbf_unallocated", "about([gbf_allocated] + [gbf_unallocated], [gbf_net_proceeds], 3 %)", None,
     {"gbf_allocated": 80, "gbf_unallocated": 20, "gbf_net_proceeds": 100}, {"gbf_allocated": 80, "gbf_unallocated": 60, "gbf_net_proceeds": 100}),
    ("pg_generation", "[pg_generation] / [pg_capacity] <= 2 * 8784", None, {"pg_generation": 5000, "pg_capacity": 1}, {"pg_generation": 5000000, "pg_capacity": 1}),
    ("tn_near_base_year", "found([tn_near_target_year])", None, {"tn_near_target_year": 2030}, {}),
    ("sk_power_cap_other", "about([sk_power_cap_total], sum_found([sk_power_cap_coal], [sk_power_cap_gas], [sk_power_cap_nuclear], [sk_power_cap_renewable], "
     "[sk_power_cap_other]), 3 %)", "found([sk_power_cap_renewable]) and found([sk_power_cap_gas]) and found([sk_power_cap_coal])",
     {"sk_power_cap_total": 100, "sk_power_cap_gas": 40, "sk_power_cap_renewable": 50, "sk_power_cap_coal": 5, "sk_power_cap_other": 5},
     {"sk_power_cap_total": 100, "sk_power_cap_gas": 40, "sk_power_cap_renewable": 30, "sk_power_cap_coal": 5, "sk_power_cap_other": 5}),
    ("sk_power_gen_coal", "about([sk_power_gen_total], sum_found([sk_power_gen_coal], [sk_power_gen_gas], [sk_power_gen_nuclear], [sk_power_gen_renewable], "
     "[sk_power_gen_other]), 3 %)", "found([sk_power_gen_renewable]) and found([sk_power_gen_gas]) and found([sk_power_gen_coal])",
     {"sk_power_gen_total": 100, "sk_power_gen_gas": 40, "sk_power_gen_renewable": 50, "sk_power_gen_coal": 10},
     {"sk_power_gen_total": 100, "sk_power_gen_gas": 40, "sk_power_gen_renewable": 30, "sk_power_gen_coal": 10}),
    *[(holder, "about([na_waste_recovered_t] + [na_waste_disposed_t], [na_waste_total_t], 2 %)", None,
       {"na_waste_recovered_t": 60, "na_waste_disposed_t": 40, "na_waste_total_t": 100},
       {"na_waste_recovered_t": 60, "na_waste_disposed_t": 30, "na_waste_total_t": 100}) for holder in ("na_waste_recovered_t", "na_waste_disposed_t")],
    *[(f"eut_{k}_enabling_pct", f"[eut_{k}_enabling_pct] + [eut_{k}_transitional_pct] <= [eut_{k}_aligned_pct] + 1.5", None,
       {f"eut_{k}_enabling_pct": 5, f"eut_{k}_transitional_pct": 3, f"eut_{k}_aligned_pct": 10},
       {f"eut_{k}_enabling_pct": 8, f"eut_{k}_transitional_pct": 6, f"eut_{k}_aligned_pct": 10}) for k in ("turnover", "capex", "opex")],
    *[(f"eut_{k}_not_eligible_pct", " + ".join(f"[eut_{k}_{p}_pct]" for p in ("aligned", "not_eligible")) + " <= 101", None,
       {f"eut_{k}_aligned_pct": 10, f"eut_{k}_not_eligible_pct": 70}, {f"eut_{k}_aligned_pct": 40, f"eut_{k}_not_eligible_pct": 70}) for k in ("turnover", "capex", "opex")],
]
