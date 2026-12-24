import type { S } from "../types";

// Words and small formats of the driver screens (spec theme-drivers, slice 3).

export const KINDS = ["regulation", "policy", "technology", "market"] as const;
export const STAGES = ["proposed", "adopted", "in_effect", "ended"] as const;
/** `in_effect` as `in force`; the other stages are words already. */
export const stageText = (stage: string): string => (stage === "in_effect" ? "in force" : stage);
export const MECHANISMS = ["demand", "cost", "supply", "ban", "subsidy", "competition"] as const;
export const BANDS = ["weak", "medium", "strong"] as const;
export const DIRECTIONS = ["positive", "negative"] as const;
export const SCHEMES = ["NACE2.1", "CPA2.1", "HS2022", "CN2026"] as const;
/** The node kinds a driver link may target, in the order the node select groups them. */
export const NODE_KINDS = [
  ["BusinessActivity", "Activities"], ["ProductTechnology", "Technologies"], ["InputMaterial", "Materials"], ["Application", "Applications"],
] as const;

export const driverHash = (driverId: string) => `#/drivers/${encodeURIComponent(driverId)}`;

/** `2 approved · 1 proposed`; the proposed part is left out when there is none. */
export const linksText = (approved: number, proposed: number): string => `${approved} approved${proposed ? ` · ${proposed} proposed` : ""}`;

export const versionText = (taxonomyId: string, version: number | null) => `${taxonomyId} v${version}`;

type Hit = S["DriverHit"];
/** Where a hit came from: the node's name, or the code that reached the company. */
export const throughText = (h: Pick<Hit, "node_name" | "scheme" | "code">): string => h.node_name ?? `${h.scheme} ${h.code}`;
