import { STATUS_LABEL, type FrameworkSummary } from "./frameworks";
import { alertCondition, screenCondition, type ScreenRule } from "./screenRules";
import type { RatingSummary } from "./ratingBoard";
import type { AlertRule, DataIssue, FeedRow, OutputItem, SchemaOverviewRow, SecurityMasterStatus, Taxonomy } from "../types";

// What Design Studio and Data Hub hold, one table per kind (spec research-workbench, slice 9; prototype `#methods` and `#reference`):
// every row is a name, a detail and a status, and links to the screen that edits it.

export type InventoryRow = { key: string; name: string; detail: string; status: string; href: string };
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

export const schemaRows = (rows: SchemaOverviewRow[]): InventoryRow[] =>
  rows.map((r) => ({ key: r.schema_id, name: r.name, detail: plural(r.field_count, "field"), status: `v${r.latest_version} · ${r.state}`, href: `#/definitions/extraction/${encodeURIComponent(r.schema_id)}` }));

export const frameworkRows = (rows: FrameworkSummary[]): InventoryRow[] =>
  rows.map((f) => ({ key: f.framework_id, name: f.name, detail: f.sectors.join(", "), status: `v${f.version} · ${STATUS_LABEL[f.status]}`, href: `#/transition/frameworks/${encodeURIComponent(f.framework_id)}` }));

/** Alert rules and screen rules together, as the Rules page lists them. */
export const ruleRows = (alerts: AlertRule[], screens: ScreenRule[], metricNames: Record<string, string>): InventoryRow[] => [
  ...alerts.map((r) => ({ key: r.rule_id, name: r.name, detail: `Alert · ${alertCondition(r)}`, status: r.enabled ? "Enabled" : "Off", href: "#/transition/rules" })),
  ...screens.map((r) => ({ key: r.rule_id, name: r.name, detail: `Screen · ${screenCondition(r, metricNames)}`, status: r.status === "draft" ? "Draft" : "Ratified", href: "#/transition/rules" })),
];

export const ratingRows = (rows: RatingSummary[]): InventoryRow[] =>
  rows.map((r) => ({ key: r.id, name: r.name, detail: plural(r.versions.length, "version"), status: `v${r.version} · ${r.status}`, href: `#/argus/ratings/${encodeURIComponent(r.id)}/v/${r.version}` }));

export const taxonomyRows = (rows: Taxonomy[]): InventoryRow[] =>
  rows.map((t) => ({ key: t.taxonomy_id ?? t.name, name: t.name, detail: `${t.theme?.activities?.length ?? 0} ${t.theme?.activities?.length === 1 ? "activity" : "activities"}`, status: `v${t.version} · ${t.status}`, href: t.taxonomy_id ? `#/taxonomy/theme/${encodeURIComponent(t.taxonomy_id)}` : "#/taxonomy" }));

const FEED_LABEL: Record<FeedRow["feed"], string> = { security_master: "Security master", holdings: "Portfolio holdings", index: "Index constituents", esg: "ESG data", news: "News" };

export const feedRows = (rows: FeedRow[]): InventoryRow[] =>
  rows.map((r) => ({
    key: `${r.feed}/${r.source_id}`, name: FEED_LABEL[r.feed], detail: [r.source_id, r.channel, r.as_of && `as of ${r.as_of}`].filter(Boolean).join(" · "),
    status: r.stale ? "Stale" : r.last_load ? (r.last_load.status === "ok" ? "OK" : "Failed") : "Not loaded", href: "#/feeds",
  }));

export const issueRows = (rows: DataIssue[]): InventoryRow[] =>
  rows.map((i, n) => ({ key: `${i.source}/${i.ref}/${n}`, name: i.title, detail: i.subject || i.detail, status: i.severity === "block" ? "Blocking" : i.severity === "warn" ? "Warning" : "Info", href: "#/issues" }));

export const exportRows = (rows: OutputItem[]): InventoryRow[] =>
  rows.map((o) => ({ key: `${o.kind}/${o.id}`, name: o.name, detail: `${o.kind}${o.version != null ? ` v${o.version}` : ""}`, status: o.status, href: "#/outputs" }));

/** The security master as two rows: the issuers it maps to and the identifiers it holds. */
export function securityMasterRows(s: SecurityMasterStatus): InventoryRow[] {
  const load = s.last_load ? (s.last_load.status === "ok" ? "OK" : "Failed") : "Not loaded";
  const ids = Object.entries(s.identifiers).filter(([, n]) => n > 0).map(([k, n]) => `${k} ${n.toLocaleString("en")}`).join(" · ");
  return [
    { key: "issuers", name: "Issuers", detail: s.issuers.toLocaleString("en"), status: load, href: "#/securityMaster" },
    { key: "identifiers", name: "Identifiers loaded", detail: ids || "—", status: load, href: "#/securityMaster" },
  ];
}
