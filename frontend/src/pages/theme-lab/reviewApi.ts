import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema.gen";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "../theme-builder/address";
import { correctRating, type CompanyRating } from "../theme-builder/themeApi";

export type ClearGroup = components["schemas"]["ClearGroup"];
type Tier = CompanyRating["rating"];

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
const decision = (t: ThemeRef, companyId: string) => ({ path: { ...at(t).path, company_id: companyId } });

/** The results nobody has to decide, in three groups, with who approved each company. */
export const useClear = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "clear", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/clear", { params: at(t) })),
  });

/** Approves these companies' clear results, or takes the approval back. */
export const setClear = async (t: ThemeRef, companyIds: string[], approved: boolean) =>
  unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/clear", { params: at(t), body: { company_ids: companyIds, approved } }));

const assign = async (t: ThemeRef, companyId: string, decide: "belongs" | "left_out" | "open", note = "") =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/{company_id}/assignment", { params: decision(t, companyId), body: { decision: decide, note } }));

export type Verdict = { kind: "approve"; note: string } | { kind: "reject"; note: string } | { kind: "override"; level: Exclude<Tier, "Unclear" | "None">; reason: string };

const UNDONE = "Correction undone";
const REJECTED = "Rejected in Review";

/** Records what the person decided on one company and answers what takes it back. A company a person left out is opened first, since a left-out company has no level to correct. */
export async function decide(t: ThemeRef, row: CompanyRating, verdict: Verdict): Promise<() => Promise<unknown>> {
  const id = row.company_id;
  if (verdict.kind === "override") {
    if (row.decision === "left_out") await assign(t, id, "open");
    await correctRating(t, id, { rating: verdict.level, reason: verdict.reason, non_public: false });
    return () => correctRating(t, id, { rating: row.rating, reason: UNDONE, non_public: false });
  }
  if (verdict.kind === "approve" && row.decision == null) { // a result nobody had to decide: what is approved is the clear result, and the note has no decision to go with
    await setClear(t, [id], true);
    return () => setClear(t, [id], false);
  }
  if (verdict.kind === "approve") {
    if (row.decision === "left_out") await assign(t, id, "open");
    await assign(t, id, "belongs", verdict.note);
    return () => assign(t, id, "open");
  }
  if (row.decision != null) {
    await assign(t, id, "left_out", verdict.note);
    return () => assign(t, id, "open");
  }
  await correctRating(t, id, { rating: "None", reason: verdict.note || REJECTED, non_public: false }); // an unclear level that nobody has decided: the level is None, and the note is the reason
  return () => correctRating(t, id, { rating: row.rating, reason: UNDONE, non_public: false });
}
