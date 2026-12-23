import type { S } from "../types";

export type GraphNode = S["GraphNode"];
export type GraphEdge = S["GraphEdge"];

/** The page that shows a version's theme graph and its activities. */
export const graphUrl = (taxonomyId: string, version: number) => `#/rdLab/activities/${encodeURIComponent(taxonomyId)}/${version}`;
