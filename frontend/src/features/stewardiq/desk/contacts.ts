import { dayMonth } from "../../../lib/issuer360.ts";
import type { S } from "../../../types";
import { STAGES } from "./engagementList.ts";

/** What the page Log contact (spec engagement-desk, slice 5) says about a contact. Nothing here reads or draws. */

export type Kind = S["ContactIn"]["kind"];
export type Group = "talk" | "post" | "shareholder";
export const GROUPS: Record<Group, string> = { talk: "Meeting or call", post: "E-mail or letter", shareholder: "Shareholder meeting" };
export const KINDS_OF: Record<Exclude<Group, "shareholder">, Partial<Record<Kind, string>>> = {
  talk: { call: "Call", meeting: "Meeting" }, post: { email: "E-mail", letter: "Letter" },
};
export const groupOf = (kind: string | null): Group => (kind === "shareholder_meeting" ? "shareholder" : kind && kind in KINDS_OF.post ? "post" : "talk");

/** Where the contact brings the engagement, as the server decides it: a talk or an answer is `Acknowledged`, a letter alone `Contacted`. */
export function stepAfter(current: string, kind: Kind, answered: boolean, promised: boolean): string {
  const reached = promised ? "Promised" : kind === "call" || kind === "meeting" || answered ? "Acknowledged" : "Contacted";
  return STAGES[Math.max(STAGES.indexOf(current), STAGES.indexOf(reached))];
}

/** What the contact means for the engagement list of its year. */
export const countsText = (kind: Kind, answered: boolean, date: string): string =>
  kind === "call" || kind === "meeting" || answered ? `Counts as engaged in ${date.slice(0, 4)}` : "Written, no reply";

/** A promise or a next step in one line. */
export const withDay = (text: string, due: string) => (due ? `${text}, ${dayMonth(due)}` : text);

/** `#/stewardiq/log`, filled with what is known already. */
export const logPath = (known: { company?: string | null; engagement?: string | null; date?: string | null } = {}): string => {
  const query = new URLSearchParams(Object.entries(known).filter((e): e is [string, string] => !!e[1])).toString();
  return `#/stewardiq/log${query && `?${query}`}`;
};
