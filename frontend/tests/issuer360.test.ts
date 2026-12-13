// Issuer 360 helpers (spec stewardiq-stewardos, slice 6): the company list, filters, dates and the recommendation mark.
import test from "node:test";
import assert from "node:assert/strict";
import { briefFileName, companyRows, companySub, dayMonth, filterCompanies, recommendationMark, tableMeeting } from "../src/lib/issuer360.ts";

const issuer = (uuid: string, name: string, engagement_count: number) => ({ company_uuid: uuid, name, sector: "Utilities", country: "DE", engagement_count });
const meeting = (id: string, uuid: string | null, date: string, open: number) =>
  ({ meeting_id: id, company_name: "Test Corp", company_uuid: uuid, meeting_date: date, items: 7, open_items: open, against_items: 3 });

test("one row per company_uuid, by name; a company with only a meeting is added once", () => {
  const rows = companyRows(
    [issuer("u2", "rwe", 1), issuer("u1", "Zeta", 0)],
    [meeting("M1", "u3", "2025-05-14", 7), meeting("M2", "u3", "2024-05-14", 0), meeting("M3", "u2", "2025-01-01", 1), meeting("M4", null, "2025-01-01", 1)],
  );
  assert.deepEqual(rows.map((r) => r.uuid), ["u2", "u3", "u1"]);
  assert.deepEqual(rows.map((r) => [r.engaged, r.votesOnly]), [[true, false], [false, true], [false, false]]);
});

test("filters by engagement and by a case-insensitive part of the name", () => {
  const rows = companyRows([issuer("u1", "RWE AG", 2), issuer("u2", "Test Corp", 0)], []);
  assert.deepEqual(filterCompanies(rows, "engaged", "").map((r) => r.uuid), ["u1"]);
  assert.deepEqual(filterCompanies(rows, "not", "").map((r) => r.uuid), ["u2"]);
  assert.deepEqual(filterCompanies(rows, "all", " TEST").map((r) => r.uuid), ["u2"]);
});

test("the sub-line names the sector and country, or the votes to decide", () => {
  const [a, b] = companyRows([{ ...issuer("u1", "A", 1), country: null }], [meeting("M1", "u3", "2025-05-14", 1)]);
  assert.equal(companySub(a), "Utilities");
  assert.equal(companySub(b), "Votes to decide");
});

test("dates read d Mon yyyy", () => {
  assert.equal(dayMonth("2025-05-14"), "14 May 2025");
  assert.equal(dayMonth("2026-03-01T00:00:00+00:00"), "1 Mar 2026");
  assert.equal(dayMonth(null), "—");
});

test("the item table belongs to the earliest meeting that still has open items", () => {
  const list = [meeting("M3", "u", "2025-09-01", 2), meeting("M2", "u", "2025-05-14", 5), meeting("M1", "u", "2024-05-14", 0)];
  assert.equal(tableMeeting(list)?.meeting_id, "M2");
  assert.equal(tableMeeting([list[2]]), undefined);
});

test("the recommendation mark: amber only where a person must act", () => {
  assert.deepEqual(recommendationMark(null), { word: "Not evaluated", kind: "none" });
  assert.deepEqual(recommendationMark({ final_direction: "against", status: "evaluated" }), { word: "against", kind: "against" });
  assert.deepEqual(recommendationMark({ final_direction: "for", status: "evaluated" }), { word: "for", kind: "for" });
  assert.deepEqual(recommendationMark({ final_direction: "for", status: "refer" }), { word: "refer", kind: "amber" });
  assert.deepEqual(recommendationMark({ final_direction: "against", status: "override_requested" }), { word: "Override requested", kind: "amber" });
  assert.deepEqual(recommendationMark({ final_direction: "against", status: "approved" }), { word: "Approved", kind: "approved" });
});

test("the briefing downloads as <issuer name> briefing.md", () => {
  assert.equal(briefFileName("Test Corp"), "Test Corp briefing.md");
});
