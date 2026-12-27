import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { issuerRef } from "../../../lib/transitionWorkbench";
import { portfoliosQuery } from "../portfolios/queries";
import type { CompanyDocumentRow, S } from "../../../types";
import { annualReport, company360, companyGaps, companyLedger, companyRiskFactors, companyStewardship, issuerDialogue, issuerMeetings, issuerNeeds, storedFilings, warRoom } from "./api";
import type { LedgerTab } from "./ledgerFormat";

const FRESH_MS = 60_000; // a ledger is point-in-time data (the ledger view uses the same)

/** One tab of a company's ledger; the same query key as the ledger view's, so a tab read twice is fetched once. */
export const useLedgerTab = (ref: string, tab: LedgerTab, enabled = true) =>
  useQuery({ queryKey: ["ledger", ref, tab], queryFn: () => companyLedger(ref, tab), staleTime: FRESH_MS, enabled });

/** The ref the plan and rating endpoints know the company by: `isin_<ISIN>`, else its id. */
export const issuerRefOf = (head: S["LedgerHead"]): string => issuerRef(head.id, head.identifiers.find((i) => i.scheme === "ISIN")?.value);

/** The latest ratified version of each rating that covers the company. */
export const useCompanyRatings = (head: S["LedgerHead"] | undefined) =>
  useQuery({ queryKey: ["ratings", "by-company", head && issuerRefOf(head)], queryFn: () => api.getRatingsByCompany(issuerRefOf(head!)), enabled: !!head, staleTime: FRESH_MS });

/** The portfolios that hold the company, by name, the largest weight first; not `readable` for a user without the right to holdings. */
export function useHolders(ref: string) {
  const holdings = useLedgerTab(ref, "holdings");
  const content = holdings.data?.content as Partial<S["HoldingsContent"]> | undefined;
  const rows = content?.holders ?? [];
  const portfolios = useQuery({ ...portfoliosQuery, enabled: rows.length > 0 });
  const holders = rows
    .map((h) => ({ ...h, name: portfolios.data?.find((p) => p.portfolio_id === h.holder_id)?.name ?? h.holder_id }))
    .sort((a, b) => (b.weight_pct ?? 0) - (a.weight_pct ?? 0));
  return { holders, readable: !!content?.holders_available, isPending: holdings.isPending || (rows.length > 0 && portfolios.isPending), error: holdings.error };
}

/** Every risk factor of the company's newest filing (the ledger's profile tab stops at ten). */
export const useRiskFactors = (ref: string) =>
  useQuery({ queryKey: ["company-risk-factors", ref], queryFn: () => companyRiskFactors(ref), staleTime: FRESH_MS });

/** Whether SEC knows the company: only then it can have filings. */
export const secNumberOf = (head: S["LedgerHead"]): string | undefined => head.identifiers.find((i) => i.scheme === "CIK" && !i.valid_to)?.value;

/** The filings with SEC that ARP keeps for the company. */
export const useStoredFilings = (head: S["LedgerHead"]) =>
  useQuery({ queryKey: ["sec-filings", head.id], queryFn: () => storedFilings(head.id), staleTime: FRESH_MS, enabled: !!secNumberOf(head) });

/** The newest annual report's sections, with the text of `section`. */
export const useAnnualReport = (head: S["LedgerHead"], section?: S["SecReportSection"]["name"]) =>
  useQuery({ queryKey: ["sec-annual-report", head.id, section ?? ""], queryFn: () => annualReport(head.id, section), staleTime: FRESH_MS, enabled: !!secNumberOf(head) });

const stewardiqKey = (name: string, companyId: string | undefined) => ["stewardiq", name, companyId];

export const useIssuerMeetings = (companyId: string | undefined) =>
  useQuery({ queryKey: stewardiqKey("issuer-meetings", companyId), queryFn: () => issuerMeetings(companyId!), staleTime: FRESH_MS, enabled: !!companyId });

/** What the Stewardship page shows: programmes, engagements, contacts, and the shareholder meetings with our votes. */
export function useStewardshipPage(companyId: string | undefined) {
  const of = <T,>(name: string, queryFn: (id: string) => Promise<T>) => ({ queryKey: stewardiqKey(name, companyId), queryFn: () => queryFn(companyId!), staleTime: FRESH_MS, enabled: !!companyId });
  return { page: useQuery(of("company-page", companyStewardship)), meetings: useIssuerMeetings(companyId) };
}

/** The programmes, the VOICE assessments and the sector barriers of one company. */
export const useWarRoom = (companyId: string | undefined) =>
  useQuery({ queryKey: stewardiqKey("warroom", companyId), queryFn: () => warRoom(companyId!), staleTime: FRESH_MS, enabled: !!companyId });

/** The holding, the next shareholder meeting, our votes with their links to topics, and the planned engagements. */
export const useCompany360 = (companyId: string | undefined) =>
  useQuery({ queryKey: stewardiqKey("company-360", companyId), queryFn: () => company360(companyId!), staleTime: FRESH_MS, enabled: !!companyId });

/** The issuers of the Stewardship pane. A stored engagement, objective or contact asks for them again with the rest. */
export const useIssuerNeeds = () => useQuery({ queryKey: ["stewardiq", "issuer-needs"], queryFn: issuerNeeds, staleTime: FRESH_MS });

/** Reads everything again that a stored engagement, objective or contact changes. */
export function useStewardshipChanged(companyId: string) {
  const cache = useQueryClient();
  return () => Promise.all([cache.invalidateQueries({ queryKey: ["stewardiq"] }), cache.invalidateQueries({ queryKey: ["ledger", companyId, "stewardship"] })]);
}

/** The company's engagements, the contacts logged on them and its shareholder meetings with our votes. */
export function useStewardship(companyId: string) {
  const of = <T,>(name: string, queryFn: (id: string) => Promise<T>) => ({ queryKey: stewardiqKey(name, companyId), queryFn: () => queryFn(companyId), staleTime: FRESH_MS });
  return { room: useQuery(of("warroom", warRoom)), dialogue: useQuery(of("dialogue", issuerDialogue)), meetings: useQuery(of("issuer-meetings", issuerMeetings)) };
}

export const gapsKey = (companyId: string) => ["company-gaps", companyId];
const ASK_AGAIN_MS = 5000;

/** The values an extraction could fill. Asked again while one runs; a change of state means the ledger may have new values. */
export function useGaps(companyId: string) {
  const cache = useQueryClient();
  return useQuery({
    queryKey: gapsKey(companyId),
    queryFn: async () => {
      const now = await companyGaps(companyId);
      const before = cache.getQueryData<typeof now>(gapsKey(companyId));
      if (before && JSON.stringify(before.gaps) !== JSON.stringify(now.gaps)) void cache.invalidateQueries({ queryKey: ["ledger", companyId] });
      return now;
    },
    refetchInterval: ({ state }) => (state.data?.gaps.some((g) => g.state === "running") ? ASK_AGAIN_MS : false),
  });
}

/** The files stored for the company, by document type. */
export const useStoredFiles = (companyId: string | undefined) =>
  useQuery({
    queryKey: ["company-files", companyId], enabled: !!companyId, staleTime: FRESH_MS,
    queryFn: async () => ((await api.listDocuments(companyId!)) as { documents: CompanyDocumentRow[] }).documents,
  });
