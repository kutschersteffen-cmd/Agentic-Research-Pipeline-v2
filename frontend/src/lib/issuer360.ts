// Meeting types of the voting API, the day formatter and the file name of the stage gap briefing. Pure, so testable.

/** A row of `GET /api/stewardship/voting/meetings`. */
export type MeetingRow = { meeting_id: string; company_name: string | null; company_uuid?: string | null; meeting_date: string | null; items: number; open_items: number; against_items: number };
type Recommendation = { final_direction: string; status: string };
type MeetingItem = { item_id: string; item_number: string | null; description: string | null; management_recommendation: string | null; recommendation: Recommendation | null };
export type MeetingDetail = { meeting_id: string; items: MeetingItem[] };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2025-05-14" (or an ISO timestamp) -> "14 May 2025"; anything else comes back as it was. */
export function dayMonth(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : (iso ?? "—");
}

export const briefFileName = (issuerName: string) => `${issuerName} briefing.md`;
