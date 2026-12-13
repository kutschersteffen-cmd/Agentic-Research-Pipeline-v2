import type { components } from "../api/schema.gen";

// Issuer 360 (spec stewardiq-stewardos, slice 6): the company list, the filters and the small formatters. Pure, so testable.

type IssuerRow = components["schemas"]["WarRoomIssuerRow"];

/** A row of `GET /api/stewardship/voting/meetings`. */
export type MeetingRow = { meeting_id: string; company_name: string | null; company_uuid?: string | null; meeting_date: string | null; items: number; open_items: number; against_items: number };
export type Recommendation = { final_direction: string; status: string };
export type MeetingItem = { item_id: string; item_number: string | null; description: string | null; management_recommendation: string | null; recommendation: Recommendation | null };
export type MeetingDetail = { meeting_id: string; items: MeetingItem[] };

export type CompanyRow = { uuid: string; name: string; sector: string | null; country: string | null; engaged: boolean; votesOnly: boolean };
export type CompanyFilter = "all" | "engaged" | "not";

/** One row per `company_uuid`: the companies of the issuer list, then the companies that only have an open meeting; by name. */
export function companyRows(issuers: IssuerRow[], meetings: MeetingRow[]): CompanyRow[] {
  const rows = new Map<string, CompanyRow>();
  for (const i of issuers) rows.set(i.company_uuid, { uuid: i.company_uuid, name: i.name, sector: i.sector, country: i.country, engaged: i.engagement_count > 0, votesOnly: false });
  for (const m of meetings) {
    if (m.company_uuid && !rows.has(m.company_uuid)) rows.set(m.company_uuid, { uuid: m.company_uuid, name: m.company_name ?? "Unnamed company", sector: null, country: null, engaged: false, votesOnly: true });
  }
  return [...rows.values()].sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base" }));
}

export function filterCompanies(rows: CompanyRow[], filter: CompanyFilter, q: string): CompanyRow[] {
  const needle = q.trim().toLowerCase();
  return rows.filter((r) => (filter === "all" || r.engaged === (filter === "engaged")) && r.name.toLowerCase().includes(needle));
}

/** "<sector> · <country>"; "Votes to decide" for a company known only from its meetings. */
export const companySub = (r: CompanyRow) => (r.votesOnly ? "Votes to decide" : [r.sector, r.country].filter(Boolean).join(" · ") || "Unclassified");

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2025-05-14" (or an ISO timestamp) -> "14 May 2025"; anything else comes back as it was. */
export function dayMonth(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : (iso ?? "—");
}

/** The meeting whose item table the dossier shows: the earliest one that still has open items. */
export const tableMeeting = (meetings: MeetingRow[]): MeetingRow | undefined =>
  meetings.filter((m) => m.open_items > 0).sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? ""))[0];

export type Mark = { word: string; kind: "against" | "for" | "amber" | "approved" | "none" };
/** The house recommendation as ProxyBeacon shows it: amber only where a person must act. */
export function recommendationMark(rec: Recommendation | null): Mark {
  if (!rec) return { word: "Not evaluated", kind: "none" };
  if (rec.status === "approved") return { word: "Approved", kind: "approved" };
  if (rec.status === "override_requested") return { word: "Override requested", kind: "amber" };
  if (rec.status === "refer") return { word: "refer", kind: "amber" };
  return { word: rec.final_direction, kind: rec.final_direction === "against" ? "against" : "for" };
}

export const briefFileName = (issuerName: string) => `${issuerName} briefing.md`;
