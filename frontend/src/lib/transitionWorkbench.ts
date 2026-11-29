/** Transition Intel workbench (spec transition-intel-workbench, slice 4): API calls, types and pure helpers
 * for the workspace row's Plan Analysis, company pages and Policies & Pathways. */
import { typedApi, unwrap } from "../api/typedClient";
import { api } from "../api/client";

export const PROJECT = "climate_transition";
export type Rating = "H" | "M" | "L";
export type OverlayStatus = "bundled" | "proposed" | "ratified";
export const REGIONS = ["European Union", "United States", "China"] as const;
type Region = (typeof REGIONS)[number];
export const REGION_SHORT: Record<string, string> = { "European Union": "EU", "United States": "US", China: "CN" };

/** The five company-page tabs; the key is the `?tab=` value (AC-67). */
export const COMPANY_TABS = [
  ["walk-talk", "Walk / Talk"],
  ["capex", "Capex & Pathway"],
  ["redlines", "Redlines, Flags & Barriers"],
  ["actions", "Actions × Tech Barriers"],
  ["coverage", "Coverage & Extraction"],
] as const;
export type CompanyTab = (typeof COMPANY_TABS)[number][0];
export const companyTab = (v: string | null): CompanyTab => (COMPANY_TABS.some(([k]) => k === v) ? (v as CompanyTab) : "walk-talk");
export const companyHref = (ref: string, tab?: CompanyTab) =>
  `#/transition/company/${encodeURIComponent(ref)}${tab ? `?tab=${tab}` : ""}`;

/** D20: the label a person reads for an overlay's status. */
export function statusLabel(status: OverlayStatus, hasBundled = true): string {
  if (status === "proposed") return "✎ Proposed";
  if (status === "ratified") return hasBundled ? "Ratified" : "Custom";
  return "Bundled";
}

type Proposal = Record<string, unknown> & { origin?: string; by?: string; at?: string; approved_sources?: unknown[] };

export interface MatrixCell {
  code: string;
  region: Region;
  rating: Rating;
  confidence?: string;
  evidence?: string;
  rationale?: string | null;
  source?: string;
  status: OverlayStatus;
  proposed: (Proposal & { rating?: Rating; confidence?: string; evidence?: string; rationale?: string }) | null;
}
export interface Criterion {
  code: string;
  sector: string;
  category: string;
  criterion: string;
  status: OverlayStatus;
}
export interface Matrix {
  regions: Region[];
  criteria: Criterion[];
  cells: Record<string, Partial<Record<Region, MatrixCell>>>;
}
export interface HistoryEntry {
  origin: "bundled" | "agent_draft" | "analyst_assessment" | "ratified";
  previous_value: Record<string, unknown> | null;
  value: Record<string, unknown> | null;
  rationale: string | null;
  by: string | null;
  at: string;
  approved_sources: unknown[];
}
export interface Pathway {
  sector: string;
  low_carbon_capex_pct: number;
  rd_tests: { id: string; label: string; value: number; unit?: string }[];
  redlines: { id: string; label: string; fact: string }[];
  delivery_kpis: { id: string; label: string; field_id: string; points: { value: number; year: number | null }[] }[];
  scenario_prices: { group: string; prices: Record<string, number> }[];
  status: OverlayStatus;
  proposed: (Proposal & { low_carbon_capex_pct?: number }) | null;
}

export interface CompanyRow {
  issuer_ref: string;
  company: string;
  sector: string | null;
  region: Region | null;
  walk_talk: { walk_pct: number | null; talk_pct: number | null };
  capex: { actual_pct: number | null; benchmark_pct: number | null; gap_pp: number | null; benchmark_status: OverlayStatus | null };
  redlines: { breached: number; flags: number; barrier_rating: Rating | null };
  abatement_on_l_or_m_tech_pct: number | null;
  coverage: { pct: number; presets: Record<string, { pct: number; missing: string[] }> };
}
export interface Analysis {
  tiles: { in_scope: number; avg_walk_pct: number | null; avg_talk_pct: number | null; redline_breaches: number; avg_coverage_pct: number | null };
  sectors: string[];
  companies: CompanyRow[];
}
export interface Lever {
  name: string | null;
  status: string | null;
  region: Region | null;
  promised_abatement_share: number | null;
  capex_allocated: number | null;
  capex_needed: number | null;
  matched_criterion: string | null;
  tech_rating: Rating | null;
  verdict: "credible" | "tech_barrier_dependent" | "unfunded_delayed" | "no_barrier_match";
}
export interface CompanyDetail extends CompanyRow {
  walk_talk_indicators: { id: string; identifier: string | null; category: string; classification: "walk" | "talk"; question: string; guideline: string; answer: unknown }[];
  capex_detail: {
    ry_pct: number | null;
    ry1_pct: number | null;
    benchmark: { low_carbon_capex_pct: number | null; status: OverlayStatus | null; proposed: Proposal | null };
    rd_tests: { id: string; label: string; value: number; company_value: unknown }[];
    delivery_kpis: { id: string; label: string; field_id: string; points: { value: number; year: number | null }[]; company_value: unknown }[];
  };
  redline_checks: { id: string; label: string; fact: string; status: "PASS" | "BREACHED" | "NO_DATA" }[];
  internal_carbon_price: number | null;
  scenario_prices: { group: string; prices: Record<string, number> }[];
  barrier_exposure: { code: string; criterion: string; category: string; regions: Partial<Record<Region, { rating: Rating; status: OverlayStatus; proposed_rating: Rating | null }>> }[];
  levers: Lever[];
  companies: { issuer_ref: string; company: string }[];
}

const pid = { project_id: PROJECT };
const cellPath = (code: string, region: string) => ({ ...pid, code, region });

export const workbench = {
  analysis: () => typedApi.GET("/api/transition-projects/{project_id}/analysis", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Analysis),
  company: (ref: string) =>
    typedApi.GET("/api/transition-projects/{project_id}/companies/{ref}/detail", { params: { path: { ...pid, ref } } }).then((r) => unwrap(r) as unknown as CompanyDetail),
  matrix: () => typedApi.GET("/api/transition-projects/{project_id}/barriers/matrix", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Matrix),
  proposeCell: (code: string, region: string, body: { rating: Rating; confidence?: string | null; evidence?: string | null; rationale?: string | null }) =>
    typedApi.PUT("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}", { params: { path: cellPath(code, region) }, body: body as never })
      .then((r) => unwrap(r) as unknown as MatrixCell),
  ratifyCell: (code: string, region: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}/ratify", { params: { path: cellPath(code, region) } })
      .then((r) => unwrap(r) as unknown as MatrixCell),
  cellHistory: (code: string, region: string) =>
    typedApi.GET("/api/transition-projects/{project_id}/barriers/cells/{code}/{region}/history", { params: { path: cellPath(code, region) } })
      .then((r) => unwrap(r) as unknown as HistoryEntry[]),
  pathways: () => typedApi.GET("/api/transition-projects/{project_id}/pathways", { params: { path: pid } }).then((r) => unwrap(r) as unknown as Pathway[]),
  proposePathway: (sector: string, body: { low_carbon_capex_pct?: number | null }) =>
    typedApi.PUT("/api/transition-projects/{project_id}/pathways/{sector}", { params: { path: { ...pid, sector } }, body: body as never })
      .then((r) => unwrap(r) as unknown as Pathway),
  ratifyPathway: (sector: string) =>
    typedApi.POST("/api/transition-projects/{project_id}/pathways/{sector}/ratify", { params: { path: { ...pid, sector } } })
      .then((r) => unwrap(r) as unknown as Pathway),
  // Research sources and the document stream arrive with slice 2 (D29); until then these answer 404.
  research: api.transitionResearch,
};

/** A cited passage the side viewer can open: a research document, the page and the quoted text. */
export interface Citation {
  doc_id: string;
  title: string;
  page: number;
  quote: string;
}

/** The citations a proposal carries in `approved_sources` (D4): entries naming a document and a page.
 * Plain source ids (no page) are listed as sources, not as cited figures. */
export function citationsOf(sources: unknown[] | undefined): Citation[] {
  const out: Citation[] = [];
  for (const s of sources ?? []) {
    if (!s || typeof s !== "object") continue;
    const o = s as Record<string, unknown>;
    const doc = (o.doc_id ?? o.source_id) as unknown;
    const page = Number(o.page);
    if (typeof doc !== "string" || !Number.isInteger(page) || page < 1) continue;
    const quote = typeof o.quote === "string" ? o.quote : "";
    if (out.some((c) => c.doc_id === doc && c.page === page && c.quote === quote)) continue; // one quote, several fields
    out.push({ doc_id: doc, title: typeof o.title === "string" ? o.title : doc, page, quote });
  }
  return out;
}

/** The URL the side viewer streams, opened on the cited page; Chromium's PDF viewer also searches the quote. */
export function documentUrl(c: Citation): string {
  const words = c.quote.trim().split(/\s+/).slice(0, 8).join(" ");
  return `${api.transitionDocumentUrl(PROJECT, c.doc_id)}#page=${c.page}${words ? `&search=${encodeURIComponent(words)}` : ""}`;
}

/** A segmented 8px bar's lit segments for a percentage: ten segments, rounded. */
export const segments = (pct: number | null | undefined): number => (pct == null ? 0 : Math.max(0, Math.min(10, Math.round(pct / 10))));

export const VERDICT_LABEL: Record<Lever["verdict"], string> = {
  credible: "Credible",
  tech_barrier_dependent: "Tech-barrier dependent",
  unfunded_delayed: "Unfunded / delayed",
  no_barrier_match: "No barrier match",
};

export const PRESET_LABEL: Record<string, string> = {
  transition_plan_indicators: "64-Ind",
  sch_transition_capex: "Capex",
  sch_transition_plan_actions: "Actions",
  sch_transition_delivery_kpis: "KPIs",
};

export const fmtPct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);
