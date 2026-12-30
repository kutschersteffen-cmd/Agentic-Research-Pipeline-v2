import { useQuery } from "@tanstack/react-query";
import type { components } from "../../api/schema.gen";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "../theme-builder/address";
import type { ThemeState } from "../theme-builder/themeApi";
import { openChanges } from "./reviewWords";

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

export const startReview = async (t: ThemeRef, body: StartReview) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews", { params: at(t), body }));

/** Only the fields that are sent change; null clears a date. */
export const changeReview = async (t: ThemeRef, id: string, body: { cut_off?: string | null; due?: string | null; leave_rule?: LeaveRule }) =>
  unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}", { params: atReview(t, id), body }));

/** `answers`: company id to the answer; null takes a decision back. */
export const decideReview = async (t: ThemeRef, id: string, answers: Record<string, Answer | null>) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}/decide", { params: atReview(t, id), body: { answers } }));

export const cancelReview = async (t: ThemeRef, id: string) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/reviews/{review_id}/cancel", { params: atReview(t, id) }));
