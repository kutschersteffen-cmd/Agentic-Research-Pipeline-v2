// The old addresses of the Portfolios area. Its pages: portfolioList.test.tsx, analyticsPage.test.tsx.
import { describe, expect, it } from "vitest";
import { redirectHash } from "../src/lib/nav";
import { areaOf, listOf } from "../src/lib/workbench";

describe("the old addresses (AC-34)", () => {
  it("sends bare Portfolio analytics and unknown sub-paths to #/portfolios, while keeping every named Portfolio Monitoring sub-tab routable", () => {
    expect(["#/portfolio-monitoring", "#/portfolio-monitoring/exposure"].map(redirectHash)).toEqual(["#/portfolios", "#/portfolios"]);
    expect(redirectHash("#/portfolio-monitoring/holdings")).toBe("#/portfolios/load");
    expect(redirectHash("#/portfolio-monitoring/monitoring")).toBe("#/portfolios/alerts");
    expect(["#/portfolio-monitoring/analytics", "#/portfolio-monitoring/emissions", "#/portfolio-monitoring/profiles", "#/portfolio-monitoring/ask"].map(redirectHash))
      .toEqual([null, null, null, null]);
  });
  it("counts Portfolios as an area with its own Left Panel, and the old tool stays in it", () => {
    expect([areaOf("#/portfolios"), areaOf("#/portfolios/p1/climate"), areaOf("#/portfolio-monitoring/holdings")]).toEqual(["portfolios", "portfolios", "portfolios"]);
    expect(listOf("portfolios")).toEqual({ root: "#/portfolios", workspace: null });
  });
});
