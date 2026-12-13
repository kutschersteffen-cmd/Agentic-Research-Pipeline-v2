/** The Argus tabs, and which tab a route marks (the top bar's tab row is gone; the sidebar lists the screens). */
const ARGUS_TABS = [
  { id: "overview", label: "Overview", href: "#/argus" },
  { id: "new", label: "New extraction", href: "#/argus/new" },
  { id: "desk", label: "Research Desk", href: "#/argus/desk" },
  { id: "ledger", label: "Company ledger", href: "#/argus/ledger" },
  { id: "ratings", label: "Ratings", href: "#/argus/ratings" },
  { id: "walkthrough", label: "Walkthrough", href: "#/argus/walkthrough" },
  { id: "settings", label: "Extraction settings", href: "#/argus/settings" },
] as const;

export type ArgusTabId = (typeof ARGUS_TABS)[number]["id"];

/** The tab a route marks: `_top` is the top-level route (always `argus`), `params` what follows it. */
export function argusTab(_top: string, params: string[]): ArgusTabId {
  const first = params[0];
  if (!first) return "overview";
  if (first === "desk") return "desk";
  if (first === "ledger") return "ledger";
  if (first === "ratings") return "ratings";
  if (first === "walkthrough") return "walkthrough";
  if (first === "settings") return "settings";
  return "new"; // #/argus/new and every #/argus/<flow>/...
}
