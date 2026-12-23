import { afterEach, describe, expect, it, vi } from "vitest";
import { downloadFile } from "../src/api/client";
import { typedApi } from "../src/api/typedClient";
import { chartPng } from "../src/features/stewardiq/proxybeacon/voteCharts";
import { dashboardsApi, downloadExport, tableWidget, widgetRows, type Widget } from "../src/features/stewardiq/proxybeacon/dashboards";

vi.mock("../src/api/client", async (importOriginal) => ({ ...(await importOriginal<typeof import("../src/api/client")>()), downloadFile: vi.fn().mockResolvedValue(undefined) }));
vi.mock("../src/features/stewardiq/proxybeacon/voteCharts", () => ({ chartPng: vi.fn().mockResolvedValue("PNG") }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.mocked(downloadFile).mockClear();
  vi.mocked(chartPng).mockClear();
});

const ok = (data: unknown) => ({ data, response: new Response(null, { status: 200 }) });
const ROW = { key: "2025", key2: "Europe", meetings: 2, items: 5, voted: 5, against_management: 2, against_pct: 40.123 };
const NONE = { year: [], company: [], category: [], country: [], region: [], sector: [], source: [], proponent: [], fund: [], legal_entity: [], against_only: false, q: null };
const widget = (patch: Partial<Widget>): Widget => ({ title: "W", group_by: "year", measure: "items", chart: "table", filters: NONE, ...patch });

describe("voting dashboards client", () => {
  it("asks /votes/stats with the filters of a widget and no empty filter", async () => {
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok({ totals: {}, rows: [ROW] }) as never);
    const rows = await widgetRows(widget({ chart: "bar", then_by: "region", filters: { ...NONE, year: [2025], fund: ["1:1"], against_only: true, q: "alpha" } }));
    expect(rows).toEqual([ROW]);
    const [path, init] = get.mock.calls[0] as unknown as [string, { params: { query: Record<string, unknown> } }];
    expect(path).toBe("/api/stewardship/voting/votes/stats");
    expect(init.params.query).toMatchObject({ group_by: "year", then_by: "region", then_limit: 6, limit: 12, year: [2025], fund: ["1:1"], against_only: true, q: "alpha" });
    expect(init.params.query.company).toBeUndefined();
    await widgetRows(widget({}));
    expect((get.mock.calls[1] as unknown as [string, { params: { query: { limit: number } } }])[1].params.query.limit).toBe(50); // a table shows 50 rows
  });

  it("asks for the widget's sources, and for all of them when it names none", async () => {
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok({ totals: {}, rows: [] }) as never);
    await widgetRows(widget({ filters: { ...NONE, source: ["vds"] } }));
    await widgetRows(widget({}));
    const sources = get.mock.calls.map((c) => (c as unknown as [string, { params: { query: { source: string[] } } }])[1].params.query.source);
    expect(sources).toEqual([["vds"], ["all"]]);
  });

  it("lists, reads, saves and deletes a dashboard on its own path", async () => {
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok([]) as never);
    const put = vi.spyOn(typedApi, "PUT").mockResolvedValue(ok({ id: "d1", title: "T", widgets: [] }) as never);
    const del = vi.spyOn(typedApi, "DELETE").mockResolvedValue(ok(undefined) as never);
    await dashboardsApi.list();
    await dashboardsApi.get("d1");
    await dashboardsApi.put({ id: "d1", title: "T", widgets: [] });
    await dashboardsApi.remove("d1");
    expect(get.mock.calls.map((c) => c[0])).toEqual(["/api/stewardship/voting/votes/dashboards", "/api/stewardship/voting/votes/dashboards/{dashboard_id}"]);
    expect(put.mock.calls[0][1]).toMatchObject({ params: { path: { dashboard_id: "d1" } }, body: { title: "T", widgets: [] } });
    expect(del.mock.calls[0][1]).toMatchObject({ params: { path: { dashboard_id: "d1" } } });
  });

  it("sends the table of each widget, and a picture only for a chart with rows", async () => {
    vi.spyOn(typedApi, "GET").mockResolvedValue(ok({ totals: {}, rows: [ROW] }) as never);
    await downloadExport("Board", [widget({ title: "Table" }), widget({ title: "Chart", chart: "bar", then_by: "region" })], "pptx");
    const [url, name, body] = vi.mocked(downloadFile).mock.calls[0] as unknown as [string, string, { title: string; scope_text: string | null; widgets: { title: string; subtitle: string; columns: string[]; rows: unknown[][]; png: string | null }[] }];
    expect(url).toMatch(/\/api\/stewardship\/voting\/votes\/dashboards\/export\/pptx$/);
    expect(name).toBe("Board.pptx");
    expect(body.scope_text).toBe("2 widgets");
    expect(body.widgets.map((w) => [w.title, w.subtitle, w.png])).toEqual([["Table", "Table", null], ["Chart", "Bars · Items", "PNG"]]);
    expect(body.widgets[1].columns).toEqual(["Year", "Region", "Meetings", "Items", "Voted", "Against management", "Against %"]);
    expect(body.widgets[1].rows).toEqual([["2025", "Europe", 2, 5, 5, 2, 40.12]]);
    await downloadExport("One", [widget({})], "xlsx");
    expect((vi.mocked(downloadFile).mock.calls[1][2] as { scope_text: string | null }).scope_text).toBeNull();
  });

  it("makes a table widget of a group with the filters of the screen", () => {
    expect(tableWidget("category", { year: "2025", source: "vds", againstOnly: true, q: "x" })).toEqual({
      title: "Items by category", group_by: "category", measure: "items", chart: "table",
      filters: { ...NONE, year: [2025], source: ["vds"], against_only: true, q: "x" },
    });
  });

  it("makes a heat map widget that splits by year, and draws it with every category and year like the screen", async () => {
    const w = tableWidget("category", {}, "heatmap");
    expect(w).toMatchObject({ chart: "heatmap", group_by: "category", then_by: "year" });
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok({ totals: {}, rows: [] }) as never);
    await widgetRows(w);
    expect(get.mock.calls[0][1]).toMatchObject({ params: { query: { limit: 40, then_limit: 12, then_by: "year" } } });
  });
});
