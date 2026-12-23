import { dayMonth } from "../../../lib/issuer360.ts";
import type { S } from "../../../types";

/** What the Engagements pages of the desk (spec engagement-desk, slice 2) say about an engagement. Nothing here reads or draws. */

export type Row = S["DeskEngagement"];
export type OnePage = S["EngagementPage"];
export type Happened = S["Happened"];
export type State = "open" | "closed";
export type EscalationStep = S["EscalateIn"]["step"];
type Labels<K extends string> = Record<K, string>;

export class AlreadyOpen extends Error {
  engagementId: string;
  constructor(message: string, engagementId: string) { super(message); this.engagementId = engagementId; }
}

export const RESULTS: Labels<S["CloseIn"]["result"]> = { reached: "Reached", partly: "Partly reached", not_reached: "Not reached", finished: "Finished" };
export const OUR_PARTS: Labels<S["CloseIn"]["our_part"]> = {
  company_confirms: "The company confirms our influence", one_of_several: "We were one of several investors", not_known: "Not known",
};
export const VIEWS: Labels<S["AnswerViewIn"]["answer"]> = { no_change: "No change", watching: "It matters, I am watching it", will_change: "I will change the position" };
/** From light to strong. */
export const ESCALATIONS: Labels<EscalationStep> = {
  letter_to_chair: "Letter to the chair", call_with_pm: "Call together with the portfolio manager", join_investors: "Join other investors",
  recommend_vote_against: "Recommend a vote against", propose_reduce: "Propose to reduce or sell",
};
/** Who should agree to a step. */
export const AGREES: Partial<Labels<EscalationStep>> = { recommend_vote_against: "The head of stewardship", propose_reduce: "The portfolio manager" };

/** The steps above the last one taken. */
export function nextEscalations(taken: Row["escalation"]): EscalationStep[] {
  const ladder = Object.keys(ESCALATIONS) as EscalationStep[];
  return ladder.slice(taken.length ? ladder.indexOf(taken[taken.length - 1].step) + 1 : 0);
}

export const engagementPath = (id: string, view?: "prepare" | "letter"): string => `#/engagements/${encodeURIComponent(id)}${view ? `/${view}` : ""}`;
export const newEngagementPath = (companyUuid?: string): string => `#/engagements/new${companyUuid ? `?company=${encodeURIComponent(companyUuid)}` : ""}`;

/** The `Goal` column. */
export const goalText = (e: Pick<Row, "goal" | "purpose">): string => e.goal ?? (e.purpose === "information" ? "Information talk" : "No goal yet");

/** The line under the goal: `Transition · Measured by: … · Until 30 Jun 2027 · Lead: …`. */
export const metaText = (e: Pick<OnePage, "theme" | "objective" | "lead">): string =>
  [
    e.theme, e.objective?.measured_by && `Measured by: ${e.objective.measured_by}`,
    e.objective?.target_date && `Until ${dayMonth(e.objective.target_date)}`, `Lead: ${e.lead || "none"}`,
  ].filter(Boolean).join(" · ");

/** The newest contact; `events` come newest first. */
export const lastContact = (events: Happened[]): Happened | undefined => events.find((e) => e.contact_id);

/** The text of an event with its days as the app writes them; the record keeps `2027-06-30`. */
export const eventText = (text: string): string => text.replace(/\b\d{4}-\d\d-\d\d\b/g, (day) => dayMonth(day));
