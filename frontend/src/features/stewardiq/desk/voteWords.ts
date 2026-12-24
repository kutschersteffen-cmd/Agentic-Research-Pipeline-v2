import type { S } from "../../../types";

/** What the page of an engagement says about our votes on the topic of its goal (spec engagement-votes-targets). Nothing here reads or draws. */

export type Votes = S["GoalVotes"];
export type Line = S["GoalVoteLine"];
export type Item = S["GoalVoteItem"];

const asWord = (vote: string): string => vote.charAt(0).toUpperCase() + vote.slice(1).replaceAll("_", " ");

/** `For`, or for several items `11 For, 1 Against`; before the meeting with where it stands in the Proxy Desk. */
export function voteText({ items, ahead }: Line): string {
  const voted = items.filter((i) => i.vote);
  if (voted.length === 0) return "—";
  const counts = new Map<string, number>();
  for (const i of voted) counts.set(asWord(i.vote!), (counts.get(asWord(i.vote!)) ?? 0) + 1);
  const said = items.length === 1 ? asWord(voted[0].vote!) : [...counts].map(([vote, n]) => `${n} ${vote}`).join(", ");
  if (!ahead) return said;
  if (voted.some((i) => i.status === "override_requested")) return `${said}, waits for approval in the Proxy Desk`;
  return `${said}, ${voted.every((i) => i.status === "approved") ? "approved" : "recommended"}`;
}
export const itemText = (i: Item): string => `${i.text}: ${i.vote ? asWord(i.vote) : "no vote recommended yet"}`;

export const SAYS: Record<Line["state"], string> = {
  fits: "Fits the goal", to_check: "Vote to check", explained: "No, with a reason", other_topic: "Not about this goal", with_board: "With the board",
  before_goal: "Before the goal was set", not_recommended: "No vote recommended yet",
};

/** The items of a coming meeting that a person can still ask to turn against the board. */
export const changeable = (line: Line): Item[] => line.items.filter((i) => i.vote && i.vote === i.board && i.status !== "approved");
