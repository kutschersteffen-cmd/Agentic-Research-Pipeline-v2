import type { Project } from "../src/types";

/** The setup of a project nobody has set up yet. */
export const SETUP: Project["setup"] = { sources: [], auto_run: false, prior_years: 2, report_due_months: 9, evidence_months: 12, revenue_share_field: null, bonds: [], themes_taken: [], reports_accepted: {} };
