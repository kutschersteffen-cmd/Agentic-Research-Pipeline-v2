import { queryOptions, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../../api/typedClient";
import { projectHref, projectKeys } from "../../../../lib/argusProjects";
import type { S } from "../../../../types";
import { DIRECTION, checks, factName, factText, ruleId, ruleName } from "../../../stewardiq/proxybeacon/reviews";
import { dateText, votesApi, withUnit, type MeetingFact, type TraceEntry } from "../../../stewardiq/proxybeacon/votes";
import { storing, readFirst } from "../../../../lib/storing";

// The meetings of Proxy USA (spec argus-project-screens, slice 4): the calls and the words of its pages.

export type Meeting = S["ProjectMeeting"];
export type MeetingPage = S["ProjectMeetingPage"];
export type Line = S["MeetingLine"];
export type MissingFact = S["MissingFact"];

export const PROXY = "proxy-usa";
const P = "/api/argus/projects/proxy-usa/meetings";
const ALL = [...projectKeys.one(PROXY), "meetings"] as const;
const at = (meeting_id: string) => ({ params: { path: { meeting_id } } });

export const meetingApi = {
  list: (past: boolean) => typedApi.GET(P, { params: { query: { past } } }).then((r) => unwrap(r).meetings),
  one: (id: string) => typedApi.GET(`${P}/{meeting_id}`, at(id)).then((r) => unwrap(r)),
  addFact: (id: string, body: S["FactIn"]) => storing(() => typedApi.POST(`${P}/{meeting_id}/facts`, { ...at(id), body }).then((r) => unwrap(r))),
  saveReason: (id: string, item_id: string, reason: string) => storing(() => typedApi.PUT(`${P}/{meeting_id}/reasons/{item_id}`, { params: { path: { meeting_id: id, item_id } }, body: { reason } }).then((r) => unwrap(r))),
  release: (id: string) => storing(() => typedApi.POST(`${P}/{meeting_id}/release`, at(id)).then((r) => unwrap(r))),
  reopen: (id: string, reason: string) => storing(() => typedApi.POST("/api/stewardship/voting/meetings/{meeting_id}/reopen", { ...at(id), body: { reason } }).then((r) => unwrap(r))),
  corrections: () => typedApi.GET("/api/argus/projects/proxy-usa/corrections").then((r) => unwrap(r).corrections),
  /** A person's own direction. An item nobody evaluated yet has no recommendation to change, so the guidelines run first. */
  decide: async (id: string, line: Line, direction: string, reason: string) => {
    let rec = line.item.recommendation?.rec_id;
    if (!rec) {
      const page = await readFirst(async () => { await votesApi.evaluate(id); return meetingApi.one(id); });
      rec = page.lines.find((l) => l.item.item_id === line.item.item_id)?.item.recommendation?.rec_id;
    }
    return storing(() => typedApi.POST("/api/stewardship/voting/recommendations/{rec_id}/override", { params: { path: { rec_id: rec! } }, body: { direction, reason } }).then((r) => unwrap(r)));
  },
};

export const meetingsQuery = (past = false) => queryOptions({ queryKey: [...ALL, past ? "past" : "next"], queryFn: () => meetingApi.list(past), staleTime: 0 });
export const meetingQuery = (id: string) => queryOptions({ queryKey: [...ALL, "one", id], queryFn: () => meetingApi.one(id), staleTime: 0 });
export const correctionsQuery = queryOptions({ queryKey: [...ALL, "corrections"], queryFn: meetingApi.corrections, staleTime: 0 });

/** After a change: the project's meetings and Proxy Desk's pages load again. */
export function useMeetingsChanged() {
  const queryClient = useQueryClient();
  return () => Promise.all([queryClient.invalidateQueries({ queryKey: ALL }), queryClient.invalidateQueries({ queryKey: ["stewardiq", "vote"] })]);
}

// --- Addresses -----------------------------------------------------------------------------------------------------

export const meetingHref = (id: string, item?: string) => `${projectHref(PROXY, `results/${encodeURIComponent(id)}`)}${item ? `?item=${encodeURIComponent(item)}` : ""}`;
export const factsHref = (id: string) => projectHref(PROXY, `review/${encodeURIComponent(id)}`);
export const PAST_HREF = `${projectHref(PROXY, "results")}?past=1`;

// --- Where a meeting stands ----------------------------------------------------------------------------------------

export const STEPS: [key: keyof Meeting["steps"], label: string][] = [
  ["filing", "Filing read"], ["facts", "Facts"], ["recommendation", "Recommendation"], ["compared", "Compared"], ["released", "Released"],
];
export const STEP_STATE: Record<Meeting["steps"]["filing"], string> = { done: "done", needs_you: "needs you", waiting: "waiting" };

export type Stand = "released" | "ready" | "reasons" | "unread" | "apply" | "facts" | "decide" | "empty";

/** What a meeting waits for next. */
export function standOf(m: Meeting): Stand {
  if (m.released_at) return "released";
  if (m.items === 0) return "empty";
  if (m.open === 0) return m.reasons_missing > 0 ? "reasons" : "ready";
  if (m.steps.filing !== "done") return "unread";
  if (m.not_evaluated > 0) return "apply";
  return m.facts_missing > 0 ? "facts" : "decide";
}

export const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

export function standText(m: Meeting): string {
  switch (standOf(m)) {
    case "released": return "Released";
    case "empty": return "No agenda yet";
    case "ready": return "Ready to release";
    case "reasons": return `${count(m.reasons_missing, "reason")} missing`;
    case "unread": return "Filing not read yet";
    case "apply": return "Guidelines not applied yet";
    case "facts": return `${count(m.facts_missing, "fact")} to decide`;
    case "decide": return `${count(m.open, "item")} to decide`;
  }
}

/** Whether a person can act on the meeting now; only then its status is amber. */
export const needsPerson = (m: Meeting): boolean => !["released", "unread", "empty"].includes(standOf(m));
/** Where that person starts. */
export const nextHref = (m: Meeting): string => (standOf(m) === "facts" ? factsHref(m.meeting_id) : meetingHref(m.meeting_id));

/** The day a meeting's work must be done by. */
export const until = (m: Meeting): string => { const day = m.cutoff_at ?? m.meeting_date; return day ? dateText(day) : "–"; };

// --- An item -------------------------------------------------------------------------------------------------------

/** The item as the ballot words it; some filings write an election as `DIRECTOR: <name>`. */
export const itemName = (line: Line): string => (line.item.description ?? "").replace(/^director:\s*/i, "Elect ");
export const directionText = (direction: string | null): string => (direction === null || direction === "refer" ? "Open" : DIRECTION[direction] ?? direction);
export const byHand = (line: Line): boolean => !line.open && !!line.item.recommendation?.override_by;

export interface Decider { rule: string; value: string | null; limit: string | null; rationale: string | null; facts: MeetingFact[] }

export const valueText = (f: MeetingFact): string => (f.value_num != null && f.fact_key.endsWith("_years") ? withUnit(f.value_num, f.fact_key) : factText(f));

/** The rule behind the item's direction: its name, the value it read, the limit and the facts with their passages. */
export function deciderOf(line: Line, facts: MeetingFact[]): Decider | null {
  const rec = line.item.recommendation;
  const fired: TraceEntry | undefined = rec && !byHand(line) ? checks(rec).find((t) => t.outcome === "fired" || t.outcome === "undisclosed") : undefined;
  if (!fired) return null;
  const read = facts.filter((f) => fired.fact_ids.includes(f.fact_id));
  return { rule: ruleName(ruleId(fired)), value: read.length === 1 ? valueText(read[0]) : fired.value ?? null, limit: fired.limit ?? null, rationale: fired.rationale ?? null, facts: read };
}

const valueAndLimit = (d: Decider) => [d.value, d.limit && `limit ${d.limit}`].filter(Boolean).join(", ");

/** Why the item stands where it does, in a few words. */
export function because(line: Line, facts: MeetingFact[]): string {
  if (byHand(line)) return "By hand";
  if (line.missing.length === 1) return `Missing: ${factName(line.missing[0].fact_key)}`;
  if (line.missing.length) return `${line.missing.length} facts missing`;
  if (!line.item.recommendation) return "Not evaluated yet";
  if (line.open) return "No rule decides it";
  const decider = deciderOf(line, facts);
  if (!decider) return "All rules passed";
  return [decider.rule, valueAndLimit(decider)].filter(Boolean).join(": ");
}

/** The first draft of a deviation's reason, from the rule, its value and its limit; for a decision by hand the person's own reason. */
export function suggestedReason(line: Line, facts: MeetingFact[]): string {
  if (byHand(line)) return line.item.recommendation!.override_reason ?? "";
  const decider = deciderOf(line, facts);
  if (!decider) return `Our guidelines recommend ${directionText(line.direction)}: every rule for this item passed.`;
  const figures = valueAndLimit(decider);
  return [`Our guidelines recommend ${directionText(line.direction)}. ${decider.rule}${figures ? `: ${figures}` : ""}.`, decider.rationale].filter(Boolean).join(" ");
}

/** What the provider says on the item. */
export function providerText(line: Line): string {
  const said = Object.entries(line.providers);
  if (said.length === 0) return "Not received";
  return said.length === 1 ? directionText(said[0][1]) : said.map(([name, d]) => `${name}: ${directionText(d)}`).join(", ");
}

/** ARP beside the provider: nothing to compare without a file, later while the item is open. */
export function comparedText(line: Line): string {
  if (Object.keys(line.providers).length === 0) return "–";
  return line.open ? "Later" : line.differs ? "Differs" : "Same";
}

/** The facts the open items lack, each once, with the items that wait for it. */
export function missingOf(page: MeetingPage): { fact: MissingFact; key: string; items: Line[] }[] {
  const found = new Map<string, { fact: MissingFact; key: string; items: Line[] }>();
  for (const line of page.lines) for (const fact of line.missing) {
    const key = `${fact.fact_key}/${fact.director_name ?? ""}`;
    const row = found.get(key) ?? { fact, key, items: [] };
    row.items.push(line);
    found.set(key, row);
  }
  return [...found.values()];
}
