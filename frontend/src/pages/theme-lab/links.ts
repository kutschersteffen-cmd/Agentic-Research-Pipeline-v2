import type { ThemeRef } from "../theme-builder/address";

export type TabId = "search" | "run" | "review" | "result" | "changes" | "delivery";
/** The address of a tab of Search & Results. */
export const tabHref = (t: ThemeRef, tab: TabId) => `#/rdLab/search/${encodeURIComponent(t.taxonomyId)}/${t.version}/${tab}`;
