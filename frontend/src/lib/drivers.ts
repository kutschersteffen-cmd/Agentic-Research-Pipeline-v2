import type { S } from "../types";
import { GAP } from "./gap.ts";

// Words and small formats of the driver screens (spec theme-drivers, slice 3).

export const KINDS = ["regulation", "policy", "technology", "market"] as const;
export const STAGES = ["proposed", "adopted", "in_effect", "ended"] as const;
/** `in_effect` as `in force`; the other stages are words already. */
export const stageText = (stage: string): string => (stage === "in_effect" ? "in force" : stage);
/** The kind of a driver as the screens say it: `regulation` is a law. */
export const kindText = (kind: string): string => (kind === "regulation" ? "Law" : kind.charAt(0).toUpperCase() + kind.slice(1));
/** The stage as a sentence start: `In force`. */
export const stageLabel = (stage: string): string => stageText(stage).replace(/^./, (c) => c.toUpperCase());
const REGIONS = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["en"], { type: "region" }) : null;
/** Where a driver applies: a two-letter code as the country or union (`EU`, `US`), else the words as stored (`global` as `Global`). */
export function placeText(jurisdiction: string): string {
  if (/^[A-Z]{2}$/.test(jurisdiction)) {
    try { return REGIONS?.of(jurisdiction) ?? jurisdiction; } catch { return jurisdiction; }
  }
  return jurisdiction.charAt(0).toUpperCase() + jurisdiction.slice(1);
}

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
export const linksText = (approved: number, proposed: number): string => `${approved} approved${proposed ? `${GAP}${proposed} proposed` : ""}`;

/** A word of the API as the screens say it: `positive` as `Positive`. */
export const cap = (w: string): string => w.charAt(0).toUpperCase() + w.slice(1);
/** The theme graph of a taxonomy by its name, not its id: `tax_electrolyser_makers` as `Electrolyser makers`. */
export const themeText = (taxonomyId: string): string => cap(taxonomyId.replace(/^tax_/, "").replace(/_/g, " "));
/** What a node is, in a word. */
export const nodeKindText = (kind: string | null | undefined): string =>
  ({ BusinessActivity: "Activity", ProductTechnology: "Technology", InputMaterial: "Material", Application: "Application" })[kind ?? ""] ?? "";

type Hit = S["DriverHit"];
/** Where a hit came from: the node's name, or the code that reached the company. */
export const throughText = (h: Pick<Hit, "node_name" | "scheme" | "code">): string => h.node_name ?? `${h.scheme} ${h.code}`;
