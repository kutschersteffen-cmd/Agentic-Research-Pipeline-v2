import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { issuerRef } from "../../../lib/frameworkAssess";
import type { CompanyDocumentRow, S } from "../../../types";
import { companyLedger } from "./api";
import type { LedgerTab } from "./ledgerFormat";

const FRESH_MS = 60_000; // a ledger is point-in-time data (the ledger view uses the same)

/** One tab of a company's ledger; the same query key as the ledger view's, so a tab read twice is fetched once. */
export const useLedgerTab = (ref: string, tab: LedgerTab) =>
  useQuery({ queryKey: ["ledger", ref, tab], queryFn: () => companyLedger(ref, tab), staleTime: FRESH_MS });

/** The ref the plan and rating endpoints know the company by: `isin_<ISIN>`, else its id. */
export const issuerRefOf = (head: S["LedgerHead"]): string => issuerRef(head.id, head.identifiers.find((i) => i.scheme === "ISIN")?.value);

/** The latest ratified version of each rating that covers the company. */
export const useCompanyRatings = (head: S["LedgerHead"] | undefined) =>
  useQuery({ queryKey: ["ratings", "by-company", head && issuerRefOf(head)], queryFn: () => api.getRatingsByCompany(issuerRefOf(head!)), enabled: !!head, staleTime: FRESH_MS });

/** The files stored for the company, by document type. */
export const useStoredFiles = (companyId: string | undefined) =>
  useQuery({
    queryKey: ["company-files", companyId], enabled: !!companyId, staleTime: FRESH_MS,
    queryFn: async () => ((await api.listDocuments(companyId!)) as { documents: CompanyDocumentRow[] }).documents,
  });
