import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema.gen";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "../theme-builder/address";
import { correctRating, type CompanyRating, type ThemeState } from "../theme-builder/themeApi";
import { openChanges } from "./reviewWords";
import { storing } from "../../lib/storing";

type Schemas = components["schemas"];
export type ReviewView = Schemas["ReviewView"];
export type ReviewRow = Schemas["ReviewRow"];
export type ReviewChange = ReviewView["changes"][number];
export type ReviewMember = Schemas["Member"];
export type LeaveRule = ReviewView["leave_rule"];
export type StartReview = Schemas["arp__api__routers__theme_builder__ReviewIn"];
export type Answer = "accept" | "keep";

const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
const atReview = (t: ThemeRef, id: string) => ({ path: { ...at(t).path, review_id: id } });
// Keys begin with "theme-builder": every action of the Theme Builder reads them again.
export const useReviews = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "reviews", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews", { params: at(t) })),
  });

/** The lists approved without a review, newest first: the first delivery, which a table of quarters keeps once reviews start. */
export const useFirstLists = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "first-lists", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/first-lists", { params: at(t) })),
  });

/** One review with its changes. It is reached through its own version only. */
export const useReview = (t: ThemeRef, reviewId: string | undefined) =>
  useQuery({
    queryKey: ["theme-builder", "review", t.taxonomyId, t.version, reviewId],
    enabled: reviewId !== undefined,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}", { params: atReview(t, reviewId!) })),
  });

/** How many changes of the open review still wait for a decision: the number on the tab Changes, and a reason the list cannot be submitted. */
export function useChangesBadge(theme: ThemeState): number {
  const open = theme.open_review;
  return openChanges(useReview({ taxonomyId: theme.taxonomy_id, version: open?.version ?? theme.version }, open?.review_id).data);
}

export const startReview = (t: ThemeRef, body: StartReview) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews", { params: at(t), body })));

/** Only the fields that are sent change; null clears a date. */
export const changeReview = (t: ThemeRef, id: string, body: { cut_off?: string | null; due?: string | null; leave_rule?: LeaveRule }) =>
  storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}", { params: atReview(t, id), body })));

/** `answers`: company id to the answer; null takes a decision back. */
export const decideReview = (t: ThemeRef, id: string, answers: Record<string, Answer | null>) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}/decide", { params: atReview(t, id), body: { answers } })));

export const cancelReview = (t: ThemeRef, id: string) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}/cancel", { params: atReview(t, id) })));

export type ClearGroup = components["schemas"]["ClearGroup"];
type Tier = CompanyRating["rating"];

const decision = (t: ThemeRef, companyId: string) => ({ path: { ...at(t).path, company_id: companyId } });

/** The results nobody has to decide, in three groups, with who approved each company. */
export const useClear = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "clear", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/clear", { params: at(t) })),
  });

/** Approves these companies' clear results, or takes the approval back. */
export const setClear = (t: ThemeRef, companyIds: string[], approved: boolean) =>
  storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/clear", { params: at(t), body: { company_ids: companyIds, approved } })));

const assign = (t: ThemeRef, companyId: string, decide: "belongs" | "left_out" | "open", note = "") =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/{company_id}/assignment", { params: decision(t, companyId), body: { decision: decide, note } })));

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
