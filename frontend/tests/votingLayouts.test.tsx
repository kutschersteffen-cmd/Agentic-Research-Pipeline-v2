import { describe, expect, it } from "vitest";
import { WIDGET_CHARTS } from "../src/components/charts/widget/figure";
import { select, votesOf } from "../src/features/stewardiq/voting/cube";
import { drawingOf, tableOf } from "../src/features/stewardiq/voting/figures";
import { READY_MADE, changed, chart, fromSaved, newWidget, subtitle, suggestedTitle, toSaved, whyNotHere, widthsOf, type Widget } from "../src/features/stewardiq/voting/layouts";
import { dateText, namesOf } from "../src/features/stewardiq/voting/names";
import { EMPTY, nameTaken, openLayout, proposedName } from "../src/features/stewardiq/voting/useLayout";
import { cube, guidelines } from "./votingFixture";

const votes = votesOf(cube());
const all = select(votes, {});
const names = namesOf(votes, guidelines);
const rowsOf = (w: Widget) => drawingOf(w, all, names).figure.rows.map((r) => [r.label, ...r.values]);

describe("a widget after a change of its settings", () => {
  const bars = chart("Title", "region", "ranking");
  it.each<[string, Partial<Widget>, Partial<Widget>]>([
    ["a split needs a chart that shows it", { then_by: "year" }, { chart: "heatmap" }],
    ["a split by vote is a stacked bar", { then_by: "vote" }, { chart: "stacked", measure: "items" }],
    ["a chart that needs a split gets one", { chart: "heatmap" }, { then_by: "year" }],
    ["diverging is split by vote", { chart: "diverging" }, { then_by: "vote" }],
    ["companies are ranked by share", { group_by: "company" }, { measure: "against_pct" }],
    ["further measures stand beside a ranking", { more: ["meetings"], then_by: "year", size: 2 }, { chart: "ranking", then_by: null, size: 3 }],
  ])("%s", (_, change, wanted) => expect(changed(bars, change)).toMatchObject({ ...change, ...wanted }));

  it("undoes what no longer fits", () => {
    const split = chart("T", "region", "heatmap", { then_by: "year" });
    expect(changed(split, { then_by: null })).toMatchObject({ chart: "ranking", then_by: null });
    expect(changed(split, { group_by: "year" })).toMatchObject({ then_by: null, chart: "bar" });
    expect(changed(chart("T", "year", "line"), { group_by: "region" }).chart).toBe("ranking");
    expect(changed(chart("T", "region", "diverging", { then_by: "vote" }), { then_by: "year" }).chart).toBe("heatmap");
    expect(changed(chart("T", "region", "donut"), { measure: "against_pct" }).chart).toBe("ranking");
    expect(changed(chart("T", "region", "ranking", { measure: "against_pct" }), { chart: "donut" }).measure).toBe("items");
    expect(changed(chart("T", "region", "ranking", { size: 2 }), { kind: "vote_lines" })).toMatchObject({ size: 4, more: [] });
  });

  it("says why a chart type does not fit", () => {
    expect(whyNotHere("line", bars)).toBe("For figures over time");
    expect(whyNotHere("line", chart("T", "year", "bar"))).toBeNull();
    expect(whyNotHere("heatmap", chart("T", "company", "ranking"))).toBe("Needs a dimension that can be split");
    expect(whyNotHere("diverging", chart("T", "vote", "donut"))).toBe("Needs a dimension that can be split by vote");
    expect(whyNotHere("donut", { ...bars, kind: "repeats" })).toBe("This widget is always a ranking");
  });

  it("names itself", () => {
    expect([suggestedTitle(newWidget("overview")), suggestedTitle(chart("", "pillar", "bar", { measure: "against_pct" })), suggestedTitle(chart("", "fund", "bar", { measure: "meetings" })), suggestedTitle({ ...bars, kind: "breaches" })])
      .toEqual(["Votes by sector", "Share against by E, S or G", "Meetings by fund", "Repeated breaches"]);
    expect(subtitle(chart("", "region", "diverging", { then_by: "vote" }))).toBe("Share of votes cast by region");
  });

  it("has widths that fit its content", () => expect([widthsOf("vote_lines"), widthsOf("key_figures"), widthsOf("chart")]).toEqual([[4, 6], [3, 4, 6], [2, 3, 4, 6]]));
});

describe("charts of parts", () => {
  it("need groups that add up: a meeting has several categories", () => {
    expect(changed(chart("", "category", "ranking", { measure: "meetings" }), { chart: "donut" })).toMatchObject({ chart: "donut", measure: "items" });
    expect(changed(chart("", "sector", "donut", { measure: "meetings" }), { group_by: "category" })).toMatchObject({ chart: "ranking", measure: "meetings" });
    expect(changed(chart("", "sector", "donut"), { measure: "meetings" })).toMatchObject({ chart: "donut", measure: "meetings" });
    expect(changed(chart("", "fund", "donut"), { measure: "fund_votes" })).toMatchObject({ chart: "donut", measure: "fund_votes" });
    expect(changed(chart("", "category", "donut"), { measure: "fund_votes" })).toMatchObject({ chart: "ranking", measure: "fund_votes" });
  });
});

describe("layouts", () => {
  it("saves a widget without its id on the screen and reads it back", () => {
    const { id: _, ...saved } = { ...chart("T", "region", "heatmap", { then_by: "year" }) };
    expect(toSaved(fromSaved(saved as never))).toEqual(saved);
    expect(toSaved({ ...chart("T", "region", "ranking"), kind: "repeats" })).toMatchObject({ kind: "repeats", group_by: null });
    expect(fromSaved({ ...saved, chart: "table", group_by: null } as never)).toMatchObject({ chart: "ranking", table: true, group_by: "company" });
  });

  it("knows the names that are taken (AC-110)", () => {
    const own = [{ id: "1", title: "V" }, { id: "2", title: "W" }];
    const taken = "A layout with this name exists.";
    expect([nameTaken("V", "overview", own, "2"), nameTaken(" overview ", "overview", own, "2"), nameTaken("W", "overview", own, "2"), nameTaken("New", "overview", own, null)]).toEqual([taken, taken, null, null]);
  });

  it("proposes a name", () => {
    expect(["Overview", "E, S and G", EMPTY].map((key) => proposedName(openLayout("overview", key)!))).toEqual(["My overview", "My E, S and G", "My layout"]);
    expect(proposedName({ key: "1", title: "V", own: "1", widgets: [], edited: false })).toBe("V");
    expect(openLayout("overview", "Nothing")).toBeNull();
  });
});

describe("figures", () => {
  it("draws every chart of every ready-made layout with a type that fits it", () => {
    for (const make of Object.values(READY_MADE.overview)) for (const w of make().filter((x) => x.kind === "chart")) {
      expect([w.title, whyNotHere(w.chart, w)]).toEqual([w.title, null]);
      expect(drawingOf(w, all, names).figure.rows.length, w.title).toBeGreaterThan(0);
      expect(tableOf({ ...w, table: true }, all, names).rows.length, w.title).toBeGreaterThan(0);
    }
    expect(WIDGET_CHARTS).toHaveLength(12);
  });

  it("runs time forward and sorts all else by size", () => {
    expect(rowsOf(chart("", "month", "line"))).toEqual([["May", 9], ["Jun", 3]]);
    expect(rowsOf(chart("", "region", "ranking", { measure: "against_pct" }))).toEqual([["Europe (ex-UK)", (100 * 5) / 9], ["North America", 0]]);
  });

  it("splits by vote with For and Against in their own colours", () => {
    const { figure } = drawingOf(chart("", "region", "stacked", { then_by: "vote" }), all, names);
    expect(figure.series).toEqual([{ key: "for", name: "For", color: 0 }, { key: "against", name: "Against", color: 1 }, { key: "do_not_vote", name: "Did not vote", color: 4 }].map((s) => expect.objectContaining({ name: s.name, color: s.color })));
    expect(figure.rows.map((r) => r.values)).toEqual([[3, 5, 1], [3, 0, 0]]);
  });

  it("puts against and for back to back as shares of the votes cast", () => {
    const [europe, america] = rowsOf(chart("", "region", "diverging", { then_by: "vote" }));
    expect(europe).toEqual(["Europe (ex-UK)", 62.5, 37.5]);
    expect(america).toEqual(["North America", 0, 100]);
  });

  it("shows several measures each with its own format", () => {
    const { figure } = drawingOf(chart("", "fund", "ranking", { measure: "meetings", more: ["against_pct"] }), all, names);
    expect(figure.ownScales).toBe(true);
    expect(figure.series.map((s) => [s.name, s.format!(2.25)])).toEqual([["Meetings", "2"], ["Share against", "2.3%"]]);
  });

  it("leaves a gap where a group has no votes for a share", () => {
    const { figure } = drawingOf(chart("", "region", "heatmap", { then_by: "year", measure: "against_pct" }), all, names);
    expect(figure.rows[1].values).toEqual([null, 0]);
  });

  it("writes the scales of the scatter chart", () => {
    const { scatter } = drawingOf(chart("", "region", "scatter"), all, names).figure;
    expect([scatter!.formatX!(3), scatter!.formatY(40), scatter!.top, scatter!.tip({ x: 1, y: 50, size: 10 })]).toEqual(["1,000", "40%", 60, "10 items\n50.0% against management"]);
  });

  it("lists every figure in the table", () => {
    const table = tableOf(chart("", "region", "ranking"), all, names);
    expect(table.columns).toEqual(["Region", "Meetings", "Items voted", "Votes against management", "Against management, %"]);
    expect(table.rows[0].cells).toEqual(["Europe (ex-UK)", "2", "9", "5", "55.6%"]);
    expect(tableOf(chart("", "region", "heatmap", { then_by: "year", measure: "against_pct" }), all, names).rows[1].cells).toEqual(["North America", "–", "0.0%"]);
  });
});

describe("names", () => {
  it("writes codes as words", () => {
    const said = ([["category", "DIRECTOR ELECTIONS"], ["category", "NEW_THING"], ["country", "DE"], ["country", "HK"], ["fund", "1:2"], ["fund", "npx_urth_demo"], ["area", "board"], ["source", "vds"], ["pillar", "E"], ["company", "DE0000000001"], ["month", "2"]] as const).map(([d, key]) => names(d, key));
    expect(said).toEqual(["Director elections", "New thing", "Germany", "Hong Kong", "DAX ETF", "MSCI World index fund", "Board composition", "Own votes", "Environment", "Acme AG", "Feb"]);
    expect(dateText("2025-05-03")).toBe("3 May 2025");
  });
});
