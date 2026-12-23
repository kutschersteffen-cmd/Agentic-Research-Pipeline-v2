import type { ArgusProfileSettings, Project } from "../src/types";

/** The setup of a project nobody has set up yet. */
export const SETUP: Project["setup"] = { sources: [], auto_run: false, prior_years: 2, report_due_months: 9, evidence_months: 12, revenue_share_field: null, bonds: [], themes_taken: [], reports_accepted: {} };

/** The settings of the default profile. */
export const STANDARD = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileSettings;
