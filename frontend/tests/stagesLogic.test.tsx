import { describe, expect, it } from "vitest";
import { dotUnit, dotsOf, fieldsOf, heldLines, layout, settingsLine, wayOf, whyOf } from "../src/pages/theme-builder/stagesLogic";
import type { FullScope, StageCompany } from "../src/pages/theme-builder/themeApi";

const co = (id: string, over: Partial<StageCompany> = {}): StageCompany => ({ company_id: id, name: id, stopped_at: null, reason: null, outcome: "Low", detail: null, ...over });
const SCOPE: FullScope = { source_id: "p1", regions: [], sectors: [], industry_codes: [], without_code: true, search_words: true, passages: 12, reported_revenue: null, company_reading: true, link_types: true, links: null, check_anyway: [], read_again: false, profile: null, study: null };

describe("the dots of a field", () => {
  it.each([1, 2, 7, 60, 498, 1249, 1500])("draws every one of %i companies once, the ones that go on first", (n) => {
    const go = Math.floor(n / 3);
    const dots = layout(n + 10, n, go);
    expect(dots.length).toBe(n);
    expect(dots.filter((d) => d.go).length).toBe(go);
    expect(dots.every((d) => d.x > 0 && d.x < 240 && d.y > 0 && d.y < 220)).toBe(true);
  });
  it.each([1, 7, 498, 1500])("keeps every dot whole inside the field (%i companies)", (n) => {
    const dots = layout(n + 10, n, Math.floor(n / 2));
    expect(dots.every((d) => d.x - d.r >= 0 && d.x + d.r <= 240 && d.y - d.r >= 0 && d.y + d.r <= 220)).toBe(true);
  });
  it("gives a small group its own dot at 5,000 companies, each group rounded up (AC-39)", () => {
    const [go, out] = [dotsOf(1247, 4), dotsOf(3, 4)];
    const dots = layout(dotsOf(5000, 4), go + out, go);
    expect(dots.filter((d) => !d.go).length).toBe(1);
  });
  it("lets one dot stand for several companies above 1,500 (AC-39)", () => {
    expect([dotUnit(1500), dotUnit(1501), dotUnit(5000)]).toEqual([1, 2, 4]);
    expect(dotsOf(5000, 4)).toBe(1250);
  });
});

describe("the fields", () => {
  const all = [co("a", { stopped_at: "filters", reason: "sector", outcome: null }), co("b", { stopped_at: "report", reason: "no_report", outcome: null }), co("c"), co("d", { stopped_at: "theme", reason: "left_out", outcome: null })];
  it("has a field Filters only when a filter left a company out, and words that follow", () => {
    expect(fieldsOf(all, true).map((f) => [f.stage, f.inside.length, f.words, f.button])).toEqual([
      ["filters", 4, "companies in the list", "1 left out"], ["report", 3, "pass your filters", "1 not checked"], ["words", 2, "have a usable report", "None dropped out"], ["theme", 2, "checked against the theme", "1 dropped out"]]);
    expect(fieldsOf(all.slice(1), false).map((f) => [f.stage, f.words])).toEqual([["report", "companies in the run"], ["words", "have a usable report"], ["theme", "checked against the theme"]]);
    expect(fieldsOf([co("c")], true)[0].words).toBe("company in the list");
  });
});

describe("the line with the settings (AC-50, AC-53)", () => {
  it("names the filters, the profile and the words of the run", () => {
    expect(settingsLine({ ...SCOPE, sectors: ["Industrials"], profile: "Narrow" }, { name: "Narrow", built_in: false, saved_at: null, saved_by: null, settings: { ...SCOPE, sectors: ["Industrials"] } }, true))
      .toBe("Profile “Narrow”: all regions, sectors: Industrials, all industry codes, search words must match, links: as the theme says.");
    expect(settingsLine({ ...SCOPE, industry_codes: ["27", "28"], without_code: false, regions: ["Europe"] }, undefined, false)).toBe("Settings: regions: Europe, all sectors, industry codes: 27, 28, the model reads all reports, links: as the theme says.");
    expect(settingsLine({ ...SCOPE, profile: "Standard" }, null, null)).toBe("Profile “Standard”: all regions, all sectors, all industry codes, search words must match, links: as the theme says.");
    expect(settingsLine({ ...SCOPE, profile: "Gone" }, undefined, null)).toBe("Profile “Gone” (changed): all regions, all sectors, all industry codes, search words must match, links: as the theme says.");
  });
});

describe("companies no model read that wait for a person", () => {
  const held = (id: string, not_read: StageCompany["not_read"]) => co(id, { outcome: "needs_person", not_read });
  const read = [co("a", { outcome: "High" }), co("b", { stopped_at: "words", reason: "not_found", outcome: null }), ...Array.from({ length: 27 }, (_, i) => co(`r${i}`))];
  const field = (fields: ReturnType<typeof fieldsOf>, stage: string) => fields.find((f) => f.stage === stage)!;

  it("counts them under the report, not under the theme check, and keeps them among Needs you (AC-37, AC-38)", () => {
    const rows = [...read, held("h", "no_matching_chunks")];
    const fields = fieldsOf(rows, true);
    expect(fields.map((f) => [f.stage, f.inside.length, f.words])).toEqual([["report", 30, "companies in the list"], ["words", 30, "have a usable report"], ["theme", 28, "checked against the theme"]]);
    expect(field(fields, "words").held.map((c) => c.company_id)).toEqual(["h"]);
    expect(field(fields, "theme").inside.some((c) => c.company_id === "h")).toBe(false);
    expect(field(fields, "words").button).toBe("1 dropped out"); // the one that is not found; the held one is not among them
    expect(rows.filter((c) => c.outcome === "needs_person")).toHaveLength(1);
  });
  it("puts a button below the column the company left, in the words of the reason (AC-39)", () => {
    const f = field(fieldsOf([...read, held("h", "no_matching_chunks")], true), "words");
    expect([f.heldButton, heldLines(f)]).toEqual(["1 not read", ["No matching passage in the report, goes to you"]]);
    const two = field(fieldsOf([held("h", "no_matching_chunks"), held("i", "no_matching_chunks"), held("j", "not_found")], true), "words");
    expect([two.heldButton, heldLines(two)]).toEqual(["3 not read", ["No matching passage in the report: 2, goes to you", "Not found by any way: 1, goes to you"]]);
  });
  it("leaves a company that has no report out of the usable reports (AC-88)", () => {
    const fields = fieldsOf([...read, held("k", "known_only")], true);
    expect(fields.map((f) => [f.stage, f.inside.length])).toEqual([["report", 30], ["words", 29], ["theme", 28]]);
    expect(heldLines(field(fields, "report"))).toEqual(["No report, but ARP knows something, goes to you"]);
  });
  it("shows the field of the models for a company the small models left out, and counts it there (AC-89)", () => {
    const fields = fieldsOf([...read, held("s", "screened_out"), held("h", "no_search_word")], true);
    expect(fields.map((f) => [f.stage, f.inside.length, f.words])).toEqual([["report", 31, "companies in the list"], ["words", 31, "have a usable report"], ["models", 29, "reach the model"], ["theme", 28, "checked against the theme"]]);
    expect(field(fields, "models").held.map((c) => c.company_id)).toEqual(["s"]);
  });
  it("changes no number for a run in which every company was read", () => {
    expect(fieldsOf(read, true).map((f) => [f.stage, f.inside.length, f.held.length])).toEqual([["report", 29, 0], ["words", 29, 0], ["theme", 28, 0]]);
  });
  it("tells their way without the steps they did not take, and names why in the list (AC-39)", () => {
    expect(wayOf(held("h", "no_matching_chunks"), false).steps).toEqual(["Has a usable report", "Needs your decision"]);
    expect(wayOf(held("k", "known_only"), true).steps).toEqual(["Passes your filters", "Needs your decision"]);
    expect(whyOf(held("h", "no_matching_chunks"))).toBe("No matching passage in the report, goes to you");
    expect(whyOf(co("x", { outcome: "needs_person" }))).toBe("Needs you");
  });
});

describe("the way through the stages", () => {
  it("lists a line for each stage a company passed, and ends with why it stopped", () => {
    expect(wayOf(co("a", { outcome: "High" }), true).steps).toEqual(["Passes your filters", "Has a usable report", "Checked against the theme", "Fits the theme: Pure play"]);
    expect(wayOf(co("a", { outcome: "needs_person" }), false).steps.at(-1)).toBe("Needs your decision");
    expect(wayOf(co("b", { stopped_at: "words", reason: "no_search_word", outcome: null, detail: "x" }), false)).toEqual({ steps: ["Has a usable report"], stop: { name: "No search word in the report", detail: "x" } });
  });
});
