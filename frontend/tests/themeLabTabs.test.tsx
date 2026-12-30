// The tabs of Search & Results that other slices have not built yet lead where today's pages do (spec theme-lab-three-pages, AC-52), and the page a theme waits on.
import { describe, expect, it } from "vitest";
import { nextHref, resolveTab, waitingTab } from "../src/pages/theme-lab/tabs";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";

const theme = (next_step: ThemeState["next_step"], unclear = 0) => ({ taxonomy_id: "t 1", version: 2, next_step, ratings: { unclear } }) as unknown as ThemeState;

describe("a tab that is not built yet", () => {
  it("keeps Review, which is built, whatever is still to decide", () => {
    expect(resolveTab("review", theme("review", 2))).toBe("review");
    expect(resolveTab("review", theme("review", 0))).toBe("review");
  });
  it("sends Changes to Search and Delivery to Result", () => {
    expect(resolveTab("changes", theme("changes"))).toBe("search");
    expect(resolveTab("delivery", theme("delivery"))).toBe("result");
  });
  it("keeps a tab that is built", () => {
    for (const id of ["search", "run", "review", "result"] as const) expect(resolveTab(id, theme("search"))).toBe(id);
  });
});

describe("the page a theme waits on", () => {
  it.each([
    ["machine", "#/rdLab/machine/t%201/2"], ["companies", "#/rdLab/companies/t%201/2"], ["search", "#/rdLab/search/t%201/2/search"], ["run", "#/rdLab/search/t%201/2/run"],
    ["review", "#/rdLab/search/t%201/2/review"], ["delivery", "#/rdLab/search/t%201/2/result"], ["changes", "#/rdLab/search/t%201/2/search"],
  ] as const)("opens %s at %s", (step, href) => expect(nextHref(theme(step))).toBe(href));
  it("opens the tab the step stands for", () => {
    expect(waitingTab(theme("run"))).toBe("run");
    expect(waitingTab(theme("machine"))).toBe("search");
  });
});
