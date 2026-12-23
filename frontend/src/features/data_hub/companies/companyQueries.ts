import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { issuerRef } from "../../../lib/transitionWorkbench";
import type { CompanyDocumentRow, S } from "../../../types";
import { companyLedger, companyRiskFactors, issuerDialogue, issuerMeetings, warRoom } from "./api";
import type { LedgerTab } from "./ledgerFormat";

const FRESH_MS = 60_000; // a ledger is point-in-time data (the ledger view uses the same)

/** One tab of a company's ledger; the same query key as the ledger view's, so a tab read twice is fetched once. */
export const useLedgerTab = (ref: string, tab: LedgerTab, enabled = true) =>
  useQuery({ queryKey: ["ledger", ref, tab], queryFn: () => companyLedger(ref, tab), staleTime: FRESH_MS, enabled });

/** The section the Ledger tab opens on without a `?tab=`: Profile, except for a company with no Trends (no provider figures, as in the demo pack)
 * but with Transition values, which opens on those. `undefined` while that is being looked up. */
export function useDefaultTab(ref: string, enabled: boolean): LedgerTab | undefined {
  const trends = useLedgerTab(ref, "trends", enabled);
  const transition = useLedgerTab(ref, "transition", enabled);
  if (!enabled || (trends.data?.content as Partial<S["TrendsContent"]> | undefined)?.years?.length) return "profile";
  if (trends.isPending || transition.isPending) return undefined;
  return (transition.data?.content as Partial<S["TransitionContent"]> | undefined)?.rows?.length ? "transition" : "profile";
}

/** The ref the plan and rating endpoints know the company by: `isin_<ISIN>`, else its id. */
export const issuerRefOf = (head: S["LedgerHead"]): string => issuerRef(head.id, head.identifiers.find((i) => i.scheme === "ISIN")?.value);

/** The latest ratified version of each rating that covers the company. */
export const useCompanyRatings = (head: S["LedgerHead"] | undefined) =>
  useQuery({ queryKey: ["ratings", "by-company", head && issuerRefOf(head)], queryFn: () => api.getRatingsByCompany(issuerRefOf(head!)), enabled: !!head, staleTime: FRESH_MS });

/** Every risk factor of the company's newest filing (the ledger's profile tab stops at ten). */
export const useRiskFactors = (ref: string) =>
  useQuery({ queryKey: ["company-risk-factors", ref], queryFn: () => companyRiskFactors(ref), staleTime: FRESH_MS });

/** The company's engagements, the contacts logged on them and its shareholder meetings with our votes. */
export function useStewardship(companyId: string) {
  const of = <T,>(name: string, queryFn: (id: string) => Promise<T>) => ({ queryKey: ["stewardiq", name, companyId], queryFn: () => queryFn(companyId), staleTime: FRESH_MS });
  return { room: useQuery(of("warroom", warRoom)), dialogue: useQuery(of("dialogue", issuerDialogue)), meetings: useQuery(of("issuer-meetings", issuerMeetings)) };
}

/** The files stored for the company, by document type. */
export const useStoredFiles = (companyId: string | undefined) =>
  useQuery({
    queryKey: ["company-files", companyId], enabled: !!companyId, staleTime: FRESH_MS,
    queryFn: async () => ((await api.listDocuments(companyId!)) as { documents: CompanyDocumentRow[] }).documents,
  });
