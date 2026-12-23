// The old addresses of the Portfolios area. Its pages: portfolioList.test.tsx, analyticsPage.test.tsx.
import { describe, expect, it } from "vitest";
import { redirectHash } from "../src/lib/nav";
import { areaOf, listOf } from "../src/lib/workbench";

describe("the old addresses (AC-75)", () => {
  it.each([
    ["#/portfolio-monitoring", "#/portfolios"],
    ["#/portfolio-monitoring/exposure", "#/portfolios"],
    ["#/portfolio-monitoring/holdings", "#/portfolios/load"],
    ["#/portfolio-monitoring/monitoring", "#/portfolios/alerts"],
    ["#/portfolio-monitoring/analytics", "#/portfolios/all/overview"],
    ["#/portfolio-monitoring/ask", "#/portfolios/all/overview"],
    ["#/portfolio-monitoring/emissions", "#/portfolios/all/emissions"],
    ["#/portfolio-monitoring/profiles", "#/companies"],
    ["#/portfolios/p1/climate", "#/portfolios/p1/emissions"],
    ["#/portfolios?group=g1", "#/portfolios"],
    ["#/portfolioMonitor", "#/issuer360"],
  ])("%s goes to %s", (from, to) => expect(redirectHash(from)).toBe(to));

  it("leaves the pages of the workspace alone", () => {
    for (const hash of ["#/portfolios", "#/portfolios/load", "#/portfolios/alerts", "#/portfolios/p1/overview", "#/portfolios/p1/esg?compare=p2"]) expect(redirectHash(hash), hash).toBeNull();
  });

  it("counts Portfolios as an area with its own Left Panel", () => {
    expect([areaOf("#/portfolios"), areaOf("#/portfolios/p1/esg"), areaOf("#/portfolios/load")]).toEqual(["portfolios", "portfolios", "portfolios"]);
    expect(listOf("portfolios")).toEqual({ root: "#/portfolios", workspace: null });
  });
});
