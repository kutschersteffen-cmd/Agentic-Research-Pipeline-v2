// The rules of the company page's Stewardship tab (spec company-page, slice 2).
import { expect, it } from "vitest";
import { againstReason, engagementRows, lastActivity, lastAgm, lastMeeting, meetingName, meetingSentence, voteSummary, type Meeting } from "../src/features/data_hub/companies/companyStewardship";

const meeting = (meeting_date: string | null, meeting_type: string | null, votes: (string | null)[] = [], against = 0): Meeting => ({
  meeting_id: `${meeting_date}-${meeting_type}`, meeting_date, meeting_type, source: "vds",
  items: votes.map((vote, i) => ({ item_number: `${i}`, description: null, proponent: null, management_recommendation: null, vote, against_management: i < against, rationale: null })),
});
const engagement = (engagement_id: string, theme: string, started_at: string | null) => ({ engagement_id, theme, started_at }) as Parameters<typeof engagementRows>[0][number];
const contact = (id: string, engagement_id: string, occurred_at: string | null) => ({ id, kind: "dialogue", occurred_at, summary: `Call ${id}`, actor: null, engagement_id });

it("sums up the votes of a meeting", () => {
  expect(voteSummary(meeting(null, null, ["FOR", "for", "ABSTAIN", "WITHHOLD", "split"]))).toBe("2 for, 1 abstained, 1 withheld, 1 split");
  expect(voteSummary(meeting(null, null, ["one_year", null, "against"]))).toBe("0 for, 1 against, 2 other");
  expect(voteSummary(meeting(null, null, ["against", "for"], 1))).toBe("1 of 2 against management");
});

it("names votes from a fund filing as such, not as ours", () => {
  const own = meeting("2026-05-20", "Annual", ["for", "for"]);
  expect(meetingSentence(own)).toBe("Annual general meeting, 2 items. Our votes: 2 for.");
  expect(meetingSentence({ ...own, source: "npx_urth_demo" })).toBe("Annual general meeting, from the fund filing, 2 items. Votes: 2 for.");
});

it("suggests a reason from our own votes only", () => {
  const filed = { ...meeting("2026-06-01", "Annual", ["against", "for"], 1), source: "npx_urth_demo" };
  expect(againstReason([filed])).toBe("");
  expect(againstReason([filed, meeting("2026-05-20", "Annual", ["against", "against", "for"], 2)])).toBe("2 of 3 votes against management at the AGM on 20 May 2026.");
});

it("the last meeting and the last AGM are held, not upcoming or undated", () => {
  const list = [meeting("2099-05-01", "Annual"), meeting("2026-06-01", "Special"), meeting("2026-05-20", "Annual/Special"), meeting("2025-05-20", "AGM"), meeting(null, "Annual")];
  expect([lastMeeting(list), lastAgm(list)]).toEqual([list[1], list[2]]);
  expect(list.map(meetingName)).toEqual(["Annual general meeting", "Special", "Annual general meeting", "Annual general meeting", "Annual general meeting"]);
  expect(meetingName(meeting(null, null))).toBe("Shareholder meeting");
});

it("puts the engagement with the newest activity first; its own start counts", () => {
  const rows = engagementRows([engagement("e1", "Old", "2024-01-01"), engagement("e2", "Pay", "2026-03-01"), engagement("e3", "No date", null)], [contact("a", "e1", "2025-01-01"), contact("b", "e1", "2099-01-01"), contact("c", "e9", "2026-04-01")]);
  expect(rows.map((r) => [r.engagement_id, r.activities.map((a) => a.summary)])).toEqual([
    ["e1", ["Call b", "Call a", "Engagement started: Old"]], ["e2", ["Engagement started: Pay"]], ["e3", []]]);
  expect(lastActivity(rows)?.summary).toBe("Engagement started: Pay");
  expect(lastActivity([])).toBeUndefined();
});
