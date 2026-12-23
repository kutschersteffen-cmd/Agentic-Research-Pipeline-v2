// Schema Workbench paths: which version a draft was opened from, and pinning a schema to Argus.
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import * as argusStart from "../src/pages/ArgusStart";
import type { DataPointSchema } from "../src/types";

afterEach(() => { vi.restoreAllMocks(); });

const field = {
  field_id: "grid_revenue", version: 1, status: "released" as const, name: "Grid revenue", description: "Reported revenue",
  data_type: "currency_amount" as const, extraction_instructions: "Use segment sales", unit: "USD",
  seed_keywords: ["grid"], source_doc_types: [], required: false,
};
const schema = (over: Partial<DataPointSchema> = {}): DataPointSchema => ({
  schema_id: "sch_grid_v1", name: "Grid", description: "", created_at: "2026-01-01", version: 1, release_flag: false,
  fields: [field], ...over,
});

describe("API client", () => {
  it("sends the version a draft was opened from", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await api.registerSchema(schema(), 3);
    await api.registerSchema(schema());
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls[0]).toMatch(/\/api\/extraction\/schemas\?base_version=3$/);
    expect(urls[1]).toMatch(/\/api\/extraction\/schemas$/);
    vi.unstubAllGlobals();
  });
});

describe("opening Argus with a schema", () => {
  it("pins the schema version on the new extraction", async () => {
    vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "f1" } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue({} as never);
    await argusStart.openNewFlow({ schema: { schema_id: "sch_grid_v1", version: 2 } });
    expect(patch).toHaveBeenCalledWith("f1", { schema_choice: {
      kind: "schema", schema_id: "sch_grid_v1", version: 2, profile: null, pinned: true } });
    expect(window.location.hash).toContain("f1");
  });
});
