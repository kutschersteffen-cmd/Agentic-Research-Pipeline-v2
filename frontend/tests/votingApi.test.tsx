import { afterEach, describe, expect, it, vi } from "vitest";
import { typedApi } from "../src/api/typedClient";
import { votingApi } from "../src/features/stewardiq/voting/api";
import { chart } from "../src/features/stewardiq/voting/layouts";

afterEach(() => vi.restoreAllMocks());
const ok = (data: unknown) => ({ data, response: new Response(null, { status: 200 }) }) as never;

describe("the voting client", () => {
  it("reads the facts, the lines and the layouts", async () => {
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok("found"));
    const answers = await Promise.all([votingApi.cube(), votingApi.guidelines(), votingApi.repeats(), votingApi.fundGroups(), votingApi.layouts(), votingApi.layout("7"), votingApi.lines({ year: ["2025"], fund: ["1:1"] }, { limit: 5 })]);
    expect(answers).toEqual(Array(7).fill("found"));
    expect(get.mock.calls.map(([path]) => (path as string).split("/votes")[1])).toEqual(["/cube", "/guidelines", "/repeats", "/fund-groups", "/dashboards", "/dashboards/{dashboard_id}", ""]);
    expect(get.mock.lastCall![1]).toMatchObject({ params: { query: { year: [2025], fund: ["1:1"], limit: 5 } } });
  });

  it("replaces the fund group of the same name and keeps the others", async () => {
    vi.spyOn(typedApi, "GET").mockResolvedValue(ok([{ name: "A", fund_ids: ["1"] }, { name: "B", fund_ids: ["2"] }]));
    const put = vi.spyOn(typedApi, "PUT").mockResolvedValue(ok([]));
    await votingApi.saveFundGroup({ name: "A", fund_ids: ["3"] });
    expect(put.mock.lastCall![1]).toEqual({ body: [{ name: "B", fund_ids: ["2"] }, { name: "A", fund_ids: ["3"] }] });
  });

  it("saves and removes a layout", async () => {
    const put = vi.spyOn(typedApi, "PUT").mockResolvedValue(ok({}));
    const remove = vi.spyOn(typedApi, "DELETE").mockResolvedValue(ok(undefined));
    await votingApi.saveLayout("7", "overview", "Mine", [chart("T", "region", "ranking")]);
    expect(put.mock.lastCall![1]).toMatchObject({ params: { path: { dashboard_id: "7" } }, body: { page: "overview", title: "Mine", widgets: [{ title: "T", group_by: "region" }] } });
    await votingApi.removeLayout("7");
    expect(remove).toHaveBeenCalledOnce();
  });
});
