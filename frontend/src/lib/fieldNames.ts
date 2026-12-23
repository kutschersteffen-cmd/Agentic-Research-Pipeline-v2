// What a stored name reads as on screen. The definitions in Design Studio keep the stored name; everywhere else a person reads this one.

/** The 64 transition-plan indicators are stored under the codes of their source list; here is what each asks about. */
const INDICATOR_NAMES: Record<string, string> = {
  A_headline_1: "Absolute GHG target",
  A_headline_2: "Intensity target fits absolute target",
  A_ambition_3: "Net zero target",
  A_ambition_4: "Net zero by 2040 or 2050",
  A_ambition_5: "Emissions halved by 2030",
  A_coverage_6: "Target covers scope 1",
  A_coverage_7: "Target covers scope 2",
  A_coverage_8: "Target covers scope 3",
  A_pathway_11: "Interim targets",
  A_pathway_12: "Interim targets fit 1.5 °C pathway",
  A_offsetting_13: "Offsets only for residual emissions",
  A_offsetting_14: "Offsets only if permanent",
  A_structure_15: "Governance structure",
  A_skills_17: "Board skills",
  A_skills_18: "Skills and capacity needs",
  A_skills_19: "Strategy to fill skill gaps",
  A_accountability_21: "Board oversight",
  A_accountability_22: "Board informed quarterly",
  A_incentives_26: "Pay linked to interim targets",
  A_transparency_29: "External assurance",
  A_transparency_30: "Same boundaries as financial accounts",
  A_management_32: "Climate in business strategy",
  A_management_33: "Quantified subtargets",
  A_management_34: "Scenario and sensitivity analysis",
  A_management_35: "Key plan assumptions",
  A_production_39: "Renewable energy strategy",
  A_production_40: "Climate solutions strategy",
  A_planning_41: "Opex planning",
  A_planning_42: "Capex planning",
  A_planning_43: "Green revenue strategy",
  A_planning_44: "R&D aligned with net zero",
  A_engagement_45: "Supplier engagement",
  A_engagement_46: "Customer and investee engagement",
  A_engagement_47: "Climate policy engagement",
  A_engagement_48: "Industry association engagement",
  A_engagement_49: "Engagement escalation",
  "A_fossil fuels_50": "No new fossil fuel supply",
  "A_fossil fuels_51": "Fossil infrastructure retirement",
  "A_fossil fuels_52": "Fossil product phase-out",
  "A_just transition_53": "Just transition strategy",
  "A_just transition_54": "Just transition plans with those affected",
  A_biosphere_55: "Nature impact strategy",
  A_biosphere_56: "Strategy to halt deforestation by 2025",
  A_biosphere_57: "Strategy to halt biodiversity loss by 2030",
  A_biosphere_58: "Water use and pollution",
  A_emissions_59: "Scope 1 emissions, past year",
  A_emissions_60: "Scope 2 emissions, past year",
  A_emissions_61: "Scope 3 emissions, past year",
  A_emissions_62: "Scope 3 categories covered",
  A_progress_66: "Annual emissions progress",
  A_progress_67: "Scope 1 emissions, 5 years",
  A_progress_68: "Scope 2 emissions, 5 years",
  A_progress_69: "Scope 3 emissions, 5 years",
  A_progress_70: "Scope 1 intensity decline",
  A_progress_71: "Scope 2 intensity decline",
  A_progress_72: "Scope 3 intensity decline",
  A_progress_73: "Drivers of emission changes",
  A_progress_74: "Deforestation progress",
  A_capex_75: "Climate-aligned capex",
  A_capex_77: "Misaligned capex",
  A_revenues_81: "Climate-aligned revenue",
  A_revenues_83: "Misaligned revenue",
  A_engagement_86: "Policy and lobbying alignment",
  A_engagement_87: "Portfolio company engagement",
};

/** A field's name for a reader: an indicator's short name, `net_sales` as "Net sales", any name with words in it as it is. */
export function fieldTitle(name: string): string {
  const known = INDICATOR_NAMES[name];
  if (known || !name.includes("_") || name.includes(" ")) return known ?? name;
  const words = name.replace(/_+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** A company's id for a reader where no name is stored: `quest_one` as "Quest One"; a ticker or an id with digits stays. */
export const companyIdText = (id: string): string =>
  /^[a-z]+(_[a-z]+)*$/.test(id) ? id.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ") : id;
