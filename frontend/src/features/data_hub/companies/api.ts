import { API_BASE, fetchFile, saveBlob } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import type { Sort } from "./companyRows";
import type { LedgerTab } from "./ledgerFormat";
import { storing } from "../../../lib/storing";

const PAGE = 100; // rows per request of the company list

export interface ListFilters { q: string; country: string | null; nace: string | null; sort?: Sort }

/** One page of `GET /api/company-list`, `offset` rows in. */
export const companyListPage = async (f: ListFilters, offset: number) =>
  unwrap(await typedApi.GET("/api/company-list", { params: { query: { q: f.q || undefined, country: f.country || undefined, nace: f.nace || undefined, sort: f.sort?.by, desc: f.sort?.desc || undefined, limit: PAGE, offset } } }));

export const companyLedger = async (ref: string, tab: LedgerTab) =>
  unwrap(await typedApi.GET("/api/companies/{ref}/ledger", { params: { path: { ref }, query: { tab } } }));

export const storedFilings = async (ref: string) =>
  unwrap(await typedApi.GET("/api/companies/{ref}/sec/filings/stored", { params: { path: { ref } } }));

/** The newest annual report's sections; the text only of the one asked for. */
export const annualReport = async (ref: string, section?: S["SecReportSection"]["name"]) =>
  unwrap(await typedApi.GET("/api/companies/{ref}/sec/annual-report", { params: { path: { ref }, query: { section } } }));

export const companyRiskFactors = async (ref: string) =>
  unwrap(await typedApi.GET("/api/companies/{ref}/risk-factors", { params: { path: { ref } } }));

const issuer = (company_uuid: string) => ({ params: { path: { company_uuid } } });
export const warRoom = async (id: string) => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/warroom", issuer(id)));
export const issuerMeetings = async (id: string) => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/meetings", issuer(id))).meetings;
/** The programmes, engagements and contacts of the Stewardship page (spec company-stewardship-page). */
export const companyStewardship = async (id: string) => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/stewardship", issuer(id)));
/** What the page says beyond the stewardship rows: the holding, the next meeting, our votes and the planned engagements (spec company-360). */
export const company360 = async (id: string) => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/company-360", issuer(id)));
/** The issuers of the Stewardship pane with what needs a person, most needs first (spec company-360, slice 4). */
export const issuerNeeds = async () => unwrap(await typedApi.GET("/api/stewardship/issuer-needs")).issuers;
/** The logged contacts of every engagement with the company. */
export const issuerDialogue = async (id: string) =>
  unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/history", { params: { path: { company_uuid: id }, query: { kind: "dialogue" } } })).items;

/** The saved groups (spec research-workbench, slices 3 and 4): `GET /api/portfolio/groups`. */
export const portfolioGroups = async () => unwrap(await typedApi.GET("/api/portfolio/groups"));

/** The issuers every portfolio holds, as the monitor ranks them. */
export const heldIssuers = async () => unwrap(await typedApi.GET("/api/portfolio/monitor", { params: { query: { top_n: 200 } } }));

export const setObjective = (ref: string, body: S["ObjectiveIn"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/engagement/companies/{ref}/objectives", { params: { path: { ref } }, body })));
export const logContact = async (ref: string, body: S["ContactIn"]) =>
  unwrap(await typedApi.POST("/api/engagement/companies/{ref}/contacts", { params: { path: { ref } }, body }));

export const escalateEngagement = (engagementId: string, body: S["EscalateIn"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/escalate", { params: { path: { engagement_id: engagementId } }, body })));
export const acknowledgeGap = (ref: string, body: S["GapIn"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/engagement/companies/{ref}/vote-gaps", { params: { path: { ref } }, body })));

export const addAnswers = (ref: string, contact_id: string, answers: S["AnswerIn"][]) =>
  storing(async () => unwrap(await typedApi.POST("/api/engagement/companies/{ref}/contacts/{contact_id}/answers", { params: { path: { ref, contact_id } }, body: { answers } })));

export const startEngagement = (ref: string, body: S["StartEngagementRequest"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/engagement/companies/{ref}/issues", { params: { path: { ref } }, body })));

export const companyGaps = async (ref: string) => unwrap(await typedApi.GET("/api/companies/{ref}/gaps", { params: { path: { ref } } }));
export const extractGaps = async (ref: string, gaps: S["Gap"]["id"][]) =>
  unwrap(await typedApi.POST("/api/companies/{ref}/gaps/extract", { params: { path: { ref } }, body: { gaps } }));

/** The released case studies of a company and its engagements (spec rfp-live-figures, slice 4). */
export const rfpCaseStudies = async (company_uuid: string) =>
  unwrap(await typedApi.GET("/api/rfp/case-studies", { params: { query: { company_uuid } } }));
export const insertCaseStudy = (projectId: number, qid: number, body: S["RfpCaseStudyIn"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/rfp/projects/{project_id}/questions/{qid}/case-study", { params: { path: { project_id: projectId, qid } }, body })));

/** Builds the one-page fact sheet and saves it under `filename`. */
export async function factSheet(company: string, format: string, filename: string): Promise<void> {
  const { blob } = await fetchFile(`${API_BASE}/api/reports/standard/company`, { format, scope: { company }, one_page: true });
  saveBlob(blob, filename);
}

/** Builds the Stewardship page or one contact as a file and saves it under `filename`. */
export async function exportStewardship(company: string, body: S["ExportRequest"], filename: string): Promise<void> {
  const { blob } = await fetchFile(`${API_BASE}/api/engagement/companies/${encodeURIComponent(company)}/export`, body);
  saveBlob(blob, filename);
}
