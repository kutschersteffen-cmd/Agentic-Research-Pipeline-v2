import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S, Served } from "../../../types";
import { useLedgerTab } from "./companyQueries";
import { storing, afterwards } from "../../../lib/storing";

// Controversial activities (spec non-involvement-verdict, slice 3): what a company does not do, with the evidence behind it.

export type Overview = Served<S["InvolvementOverview"]>;
export type ActivityVerdict = Overview["activities"][number];
export type Item = ActivityVerdict["items"][number];
export type Block = Overview["blocks"][number];
export type Dropped = Overview["dropped_corrections"][number];
export type Rules = Served<S["RulesVersion"]>;
export type RulesDraft = S["VerdictRules"];

export const VERDICTS: Record<ActivityVerdict["verdict"], string> = {
  no_statement: "No statement possible", involved: "Involved", limited: "Evidence incomplete",
  not_involved_stated: "Not involved, stated", not_involved_derived: "Not involved, derived",
};
export const blockName = (b: Pick<Block, "kind" | "segment">): string => (b.kind === "profile" ? "Company profile" : `Segment ${b.segment ?? "without a name"}`);
export const pct = (n: number): string => (n > 0 && n < 0.05 ? "<0.1 %" : `${n.toFixed(1)} %`);

export const hasEvidence = (o: Overview): boolean => o.evidence_version !== null;
export const notInvolved = (o: Overview): number => o.activities.filter((a) => a.verdict.startsWith("not_involved")).length;

/** The title of the document a text stands in; null when no document is stored for it. */
export function useDocumentTitle(ref: string): (place: Pick<Item, "doc_id" | "doc_year">) => string | null {
  const documents = (useLedgerTab(ref, "sources").data?.content as Partial<S["SourcesContent"]> | undefined)?.documents;
  return ({ doc_id, doc_year }) => (doc_id ? documents?.find((d) => d.doc_id === doc_id)?.title ?? `Document${doc_year ? ` of ${doc_year}` : ""}` : null);
}

const COLLECTING_MS = 3000;
const overviewKey = (ref: string) => ["involvement", ref];
const RULES_KEY = ["involvement-rules"];

const of = (ref: string, year: number | null) => ({ path: { ref }, query: { year: year ?? undefined } });

/** Every activity with its verdict and evidence; read again every few seconds while the evidence is being collected. */
export const useInvolvement = (ref: string) => useQuery({
  queryKey: overviewKey(ref),
  queryFn: async (): Promise<Overview> => unwrap(await typedApi.GET("/api/companies/{ref}/involvement", { params: { path: { ref } } })) as Overview,
  refetchInterval: (q) => (q.state.data?.collection === "running" ? COLLECTING_MS : false),
});

export const useRules = () => useQuery({ queryKey: RULES_KEY, queryFn: async (): Promise<Rules> => unwrap(await typedApi.GET("/api/involvement/rules")) as Rules });

/** The changes a person can make to the evidence of `year`. Whatever happens, the verdicts are read again: a refusal means that they changed. */
export function useInvolvementChange<T>(ref: string, change: (input: T) => Promise<unknown>) {
  const queries = useQueryClient();
  return useMutation({ mutationFn: change, onSettled: (_, error) => afterwards(error, queries.invalidateQueries({ queryKey: overviewKey(ref) })) });
}
export const collect = async (ref: string) => unwrap(await typedApi.POST("/api/companies/{ref}/involvement/collect", { params: { path: { ref } } }));
export const rejectItem = (ref: string, year: number | null, item_id: string, rejected: boolean) =>
  storing(async () => unwrap(await typedApi.PUT("/api/companies/{ref}/involvement/items/{item_id}", { params: { ...of(ref, year), path: { ref, item_id } }, body: { rejected } })));
export const addItem = (ref: string, year: number | null, body: S["NewItem"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/companies/{ref}/involvement/items", { params: of(ref, year), body })));
export const correctFit = (ref: string, year: number | null, block: string, activity: string, body: S["FitCorrection"]) =>
  storing(async () => unwrap(await typedApi.PUT("/api/companies/{ref}/involvement/fits/{block}/{activity}", { params: { ...of(ref, year), path: { ref, block, activity } }, body })));
export const confirmVerdict = (ref: string, o: Overview, a: ActivityVerdict) =>
  storing(async () => unwrap(await typedApi.POST("/api/companies/{ref}/involvement/{activity}/confirm", {
    params: { ...of(ref, o.year), path: { ref, activity: a.activity } },
    body: { verdict: a.verdict, rules_version: o.rules_version, evidence_version: o.evidence_version },
  })));

export const exportInvolvement = (ref: string, year: number | null) =>
  downloadFile(`${API_BASE}/api/companies/${encodeURIComponent(ref)}/involvement/export.xlsx${year ? `?year=${year}` : ""}`, "controversial-activities.xlsx");

export const previewRules = async (body: RulesDraft) => unwrap(await typedApi.POST("/api/involvement/rules/preview", { body }));
/** Saved rules act on every company at once. */
export function useSaveRules() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: S["NewRules"]) => storing(async () => unwrap(await typedApi.PUT("/api/involvement/rules", { body })) as Rules),
    onSuccess: async (saved) => {
      queries.setQueryData(RULES_KEY, saved);
      await queries.invalidateQueries({ queryKey: ["involvement"] });
    },
  });
}
