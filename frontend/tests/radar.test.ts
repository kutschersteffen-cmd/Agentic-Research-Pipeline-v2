// Theme Radar helpers (spec theme-radar-screen): filters, words and chart layout.
import { test } from "node:test";
import assert from "node:assert/strict";
import { filterThemes, flagLine, layoutRadar, niceScale, sourceMixText, statusGroup, statusLabel, type StatusGroup } from "../src/lib/radar.ts";
import type { RadarFlag, RadarTheme } from "../src/types.ts";

const theme = (id: string, over: Partial<RadarTheme>): RadarTheme => ({
  radar_id: id, label: `Theme ${id}`, flag: "steady", burst: 0, share: 0.1, baseline_share: 0.1, first_period: "p1", last_period: "p2", status: "none",
  candidate: null, source_mix: {}, company_count: 3, labels: [], history: [{ period: "p1", mention_count: 5, share: 0.1, burst: 0 }, { period: "p2", mention_count: 6, share: 0.1, burst: 0 }], ...over,
});

test("candidate and under_review both read To review", () => {
  assert.equal(statusGroup("candidate"), "review");
  assert.equal(statusGroup("under_review"), "review");
  assert.equal(statusLabel("under_review"), "To review");
  assert.equal(statusLabel("promoted"), "Already a theme");
});

test("filters combine with OR inside a group and AND across groups", () => {
  const all = [theme("a", { flag: "rising", status: "candidate" }), theme("b", { flag: "cooling", status: "rejected" }), theme("c", { flag: "rising", status: "rejected" })];
  const ids = (f: RadarFlag[], s: StatusGroup[]) => filterThemes(all, new Set(f), new Set(s)).map((t) => t.radar_id);
  assert.deepEqual(ids([], []), ["a", "b", "c"]);
  assert.deepEqual(ids(["rising", "cooling"], []), ["a", "b", "c"]);
  assert.deepEqual(ids(["rising"], ["rejected"]), ["c"]);
  assert.deepEqual(ids(["rising"], ["review", "rejected"]), ["a", "c"]);
});

test("source mix lists the non-zero counts in key order", () => {
  assert.equal(sourceMixText({ jobs: 0, regulators: 4, news: 10, filings: 6, research: 0 }), "news 10\u2003filings 6\u2003regulators 4");
});

test("the flag line names the burst and the shares; a new theme says it has no growth rate yet", () => {
  assert.equal(flagLine(theme("a", { flag: "accelerating", burst: 73.6362, share: 0.2, baseline_share: 0.05 })), "Accelerating\u2003jump 73.6\u2003share 20.0% vs 5.0% baseline");
  assert.equal(flagLine(theme("a", { flag: "new" })), "New this scan: no growth rate until its second scan.");
});

test("axis maxima round up to 1, 2 or 5 times a power of ten", () => {
  assert.deepEqual(niceScale(73.6), { max: 80, step: 20 });
  assert.deepEqual(niceScale(10), { max: 10, step: 2 });
  assert.deepEqual(niceScale(210), { max: 250, step: 50 });
});

test("no two labels overlap and every dot stays inside the plot", () => {
  const crowd = Array.from({ length: 12 }, (_, i) => theme(`t${i}`, {
    label: `A fairly long theme name ${i}`, burst: (i % 4) * 2.5, history: [{ period: "p1", mention_count: 20 + (i % 3) * 3, share: 0.1, burst: 0 }, { period: "p2", mention_count: 20 + (i % 3) * 3, share: 0.1, burst: (i % 4) * 2.5 }],
  }));
  const layout = layoutRadar(crowd, 250);
  const boxes = layout.dots.filter((d) => d.text).map((d) => {
    const w = d.label.length * 6.3;
    const x0 = d.text!.anchor === "start" ? d.text!.x : d.text!.anchor === "end" ? d.text!.x - w : d.text!.x - w / 2;
    return { x0, x1: x0 + w, y0: d.text!.y - 11, y1: d.text!.y + 2 };
  });
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    assert.ok(a.x1 <= b.x0 || b.x1 <= a.x0 || a.y1 <= b.y0 || b.y1 <= a.y0, `labels ${i} and ${j} overlap`);
  }
  for (const d of layout.dots) assert.ok(d.x >= layout.plot.left && d.x <= layout.plot.right && d.y >= layout.plot.top && d.y <= layout.plot.bottom);
});

test("a tail needs two scans with mentions and ends at its dot", () => {
  const one = layoutRadar([theme("a", { history: [{ period: "p1", mention_count: 0, share: 0, burst: 0 }, { period: "p2", mention_count: 5, share: 0.1, burst: 2 }] })], 250);
  assert.equal(one.dots[0].tail, null);
  const two = layoutRadar([theme("a", { burst: 2, history: [{ period: "p1", mention_count: 4, share: 0.1, burst: 0 }, { period: "p2", mention_count: 6, share: 0.1, burst: 2 }] })], 250);
  const last = two.dots[0].tail!.split(" ").pop()!.split(",").map(Number);
  assert.deepEqual([Math.round(last[0]), Math.round(last[1])], [Math.round(two.dots[0].x), Math.round(two.dots[0].y)]);
});
