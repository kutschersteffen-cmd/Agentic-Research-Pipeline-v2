import { dayMonth } from "../../../lib/issuer360.ts";
import type { S } from "../../../types";
import { GAP, spaced } from "../../../lib/gap.ts";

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
/** The one ladder of the whole app (spec company-360, decision 1), from light to strong. */
export const ESCALATIONS: Labels<EscalationStep> = {
  private_engagement: "Private Engagement", written_escalation_to_board: "Written Escalation to Board", escalation_to_chair: "Escalation to Chair",
  vote_against_management: "Vote Against Management", file_or_cofile_resolution: "File / Co-file Resolution", public_statement: "Public Statement",
};
const LADDER = Object.keys(ESCALATIONS) as EscalationStep[];
/** `Stage 3 · Escalation to Chair`. */
export const stageText = (step: EscalationStep): string => `Stage ${LADDER.indexOf(step) + 1}${GAP}${ESCALATIONS[step]}`;
/** Who should agree to a stage. */
export const AGREES: Partial<Labels<EscalationStep>> = { vote_against_management: "The head of stewardship" };

/** The stages above the current one. */
export const nextEscalations = (current: EscalationStep): EscalationStep[] => LADDER.slice(LADDER.indexOf(current) + 1);

export const engagementPath = (id: string, view?: "prepare" | "letter"): string => `#/engagements/${encodeURIComponent(id)}${view ? `/${view}` : ""}`;
export const newEngagementPath = (companyUuid?: string): string => `#/engagements/new${companyUuid ? `?company=${encodeURIComponent(companyUuid)}` : ""}`;

/** The `Goal` column. */
export const goalText = (e: Pick<Row, "goal" | "purpose">): string => e.goal ?? (e.purpose === "information" ? "Information talk" : "No goal yet");

/** The line under the goal: `Transition · Measured by: … · Until 30 Jun 2027 · Lead: …`. */
export const metaText = (e: Pick<OnePage, "theme" | "objective" | "lead">): string =>
  [
    e.theme, e.objective?.measured_by && `Measured by: ${e.objective.measured_by}`,
    e.objective?.target_date && `Until ${dayMonth(e.objective.target_date)}`, `Lead: ${e.lead || "none"}`,
  ].filter(Boolean).join(GAP);

/** The newest contact; `events` come newest first. */
export const lastContact = (events: Happened[]): Happened | undefined => events.find((e) => e.contact_id);

/** The text of an event with its days as the app writes them; the record keeps `2027-06-30`. */
export const eventText = (text: string): string => spaced(text).replace(/\b\d{4}-\d\d-\d\d\b/g, (day) => dayMonth(day));
