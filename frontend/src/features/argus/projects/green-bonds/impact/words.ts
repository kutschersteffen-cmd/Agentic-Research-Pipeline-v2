import type { BondState, CheckKey, CheckState, Criterion, EnvironmentalGoal, GoalMeasure, Level, Measure, Stage, TaxonomyProfile } from "./impactApi";

// How the pages of Green Bonds name and write what the API sends.

export const MEASURES: Record<Measure, { name: string; unit: string }> = {
  ghg_avoided: { name: "Avoided CO₂", unit: "t a year" },
  re_generation: { name: "Renewable energy generated", unit: "MWh a year" },
  re_capacity: { name: "Renewable capacity installed", unit: "MW" },
  energy_savings: { name: "Energy saved", unit: "MWh a year" },
};

/** `need`: a person has to do something before the bond can have a figure. */
export const STATES: Record<BondState, { name: string; what: string; need?: true }> = {
  counted: { name: "Counted", what: "The report covers the bond and gives a yearly figure" },
  other_goal: { name: "Main goal is not climate", what: "The money is for recycling, water or nature, so a missing CO₂ figure is no gap" },
  not_usable: { name: "Figure cannot be used", what: "A figure for several years, for grids, or without the amount it relates to" },
  not_reported: { name: "No CO₂ figure reported", what: "The report gives none; it is not zero" },
  older_bond_only: { name: "Report on an older bond only", what: "Its figures do not count for this bond" },
  not_accessible: { name: "Report blocked", what: "The issuer's website refuses; download the report by hand", need: true },
  not_found: { name: "No report found", what: "The issuer seems to have published none yet" },
  not_read: { name: "Not read yet", what: "Nobody has looked for a report of this bond", need: true },
};

/** Whether avoided CO₂ has happened, the surest first. */
export const STAGES: Record<Stage, { name: string; what: string }> = {
  realised: { name: "Realised", what: "The projects run, and the quantity was measured in the reporting year" },
  modelled: { name: "Estimated in operation", what: "The projects run; the quantity comes from a model, an energy certificate or an average" },
  expected: { name: "Expected", what: "Planned or being built, or a forecast for later years" },
  open: { name: "Mixed or not stated", what: "The report puts running and future projects together, or does not say which they are" },
};

export const ENVIRONMENT: Record<EnvironmentalGoal, string> = {
  climate: "Climate protection", adaptation: "Adaptation to climate change", water: "Water", circular_economy: "Circular economy", pollution: "Less pollution", biodiversity: "Biodiversity and land",
};

export const GOAL_MEASURES: Record<GoalMeasure, { name: string; unit: string }> = {
  material_reused: { name: "Waste avoided or material reused", unit: "t a year" },
  waste_treated: { name: "Waste treated", unit: "t a year" },
  water_saved: { name: "Water saved or reused", unit: "m³ a year" },
  wastewater_treated: { name: "Wastewater treated", unit: "m³ a year" },
  drinking_water: { name: "Drinking water supplied", unit: "m³ a year" },
  land_managed: { name: "Land managed sustainably", unit: "ha" },
};

export const LEVELS: Record<Level, string> = { bond: "This bond", issue_year: "All bonds of the issue year", portfolio: "The issuer's whole green portfolio" };

export const CRITERION_STATUS: Record<Criterion["status"], string> = { met: "Met", partly: "Partly met", not_met: "Not met", not_due: "Not due yet", not_verifiable: "Cannot be verified" };

export const CHECKS: Record<CheckKey, { name: string; what: string }> = {
  exclusions: { name: "Excluded activities", what: "Whether the bond pays for weapons, tobacco, coal, oil, gas or electricity with much CO₂" },
  conduct: { name: "Conduct of the issuer", what: "Whether the issuer breaks the UN Global Compact or the OECD Guidelines" },
  label: { name: "Proof of the green label", what: "Whether a document of the issuer calls the bond green" },
  documents: { name: "Documents with kind and date", what: "Needed for each document before a result is released" },
  assignment: { name: "Report belongs to the bond", what: "Whether a person has confirmed it" },
};
export const CHECK_STATES: Record<CheckState, string> = { fine: "In order", person: "Needs a person", open: "Open", not_needed: "Not needed" };
export const PROOF: Record<TaxonomyProfile["uses"][number]["level"], string> = { confirmed: "Confirmed by a reviewer", evidenced: "Shown in the report", claimed: "Only claimed", open: "Not stated", below: "Below the limit", no_activity: "On no list" };
export const ROLES = { enabling: "enabling", transitional: "transitional" };

const FIELDS: Record<string, string> = {
  pool_amount: "Total amount", use_of_proceeds: "Use of proceeds", project_region: "Region of the projects", eu_taxonomy: "EU taxonomy", sdg_link: "UN goal (SDG)",
  water_saved_m3: "Water saved", water_treated_m3: "Water treated", drinking_water_m3: "Drinking water supplied", waste_avoided_t: "Waste avoided", waste_treated_t: "Waste treated", material_recycled_t: "Material recycled",
  households_supplied: "Households supplied", people_served: "People served", passengers: "Passengers", ev_financed: "Electric vehicles financed", certified_area_m2: "Certified floor area",
  homes_financed: "Homes financed", network_km: "Network length", land_hectares: "Land area", absolute_emissions_t: "Emissions of the projects", ghg_captured: "CO₂ captured", report_statement: "Quote for the investor report", impact_stage: "How far it has happened", financed_part: "Financed part", figure_country: "Country",
  main_goal: "Main goal", taxonomy_use: "EU taxonomy, climate criterion", taxonomy_test: "EU taxonomy, further test", taxonomy_activity: "EU taxonomy, activity", other: "Other figure",
};
export const fieldName = (field: string) => MEASURES[field as Measure]?.name ?? FIELDS[field] ?? field.replaceAll("_", " ");

/** What a statement of a report says, in words; it has no number of its own, at most the part it holds for. */
export const STATEMENTS: Record<string, (said: string) => string> = {
  impact_stage: (said) => STAGES[said as Stage]?.name ?? said, main_goal: (said) => ENVIRONMENT[said as EnvironmentalGoal] ?? said,
  taxonomy_use: (said) => PROOF[said as keyof typeof PROOF] ?? said, taxonomy_test: (said) => PROOF[said as keyof typeof PROOF] ?? said,
  taxonomy_activity: (said) => (said === "none" ? "On no list" : said), figure_country: (said) => said, financed_part: () => "Only the financed part",
};
export const TESTS: Record<string, string> = { dnsh: "No significant harm", safeguards: "Minimum safeguards" };

/** The UN Sustainable Development Goals by number, in their short names. */
export const GOALS = ["", "No poverty", "Zero hunger", "Good health and well-being", "Quality education", "Gender equality", "Clean water and sanitation", "Affordable and clean energy",
  "Decent work and economic growth", "Industry, innovation and infrastructure", "Reduced inequalities", "Sustainable cities and communities", "Responsible consumption and production",
  "Climate action", "Life below water", "Life on land", "Peace, justice and strong institutions", "Partnerships for the goals"];

const PARTS: Record<string, string> = { Unallocated: "Not allocated yet", Mixed: "Not split", "Other/Mixed": "Not split" };
export const partName = (name: string) => PARTS[name] ?? name;

export const amountText = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: Math.abs(value) < 100 ? 1 : 0 });
export const shareText = (share: number) => `${(100 * share).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`;
export const millions = (value: number) => `${(value / 1e6).toLocaleString("en-US", { maximumFractionDigits: 2 })} m`;
export const signed = (value: number) => (Math.abs(value) < 0.05 ? "0" : `${value > 0 ? "+" : "−"}${amountText(Math.abs(value))}`);
/** `22 to 26 %`, or one figure where both ends round to the same. */
export const rangeText = (low: number, high: number) => (Math.round(100 * low) === Math.round(100 * high) ? `${Math.round(100 * low)} %` : `${Math.round(100 * low)} to ${Math.round(100 * high)} %`);

/** How a standard stands to a use of proceeds. */
export const SCOPES = { in_scope: "In scope", with_condition: "With a condition", needs_person: "A person decides", silent: "Not named", out_of_scope: "Out of scope", not_allocated: "Not allocated yet" };
