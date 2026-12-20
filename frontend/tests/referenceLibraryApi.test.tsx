import { describe, expect, it, vi } from "vitest";
import { typedApi } from "../src/api/typedClient";
import { referenceLibraryApi } from "../src/lib/referenceLibrary";

vi.mock("../src/api/typedClient", () => ({
  typedApi: {
    GET: vi.fn().mockResolvedValue({ data: { ok: true }, error: undefined }),
    POST: vi.fn().mockResolvedValue({ data: { ok: true }, error: undefined }),
  },
  unwrap: <T,>(res: { data?: T }) => res.data as T,
}));

describe("referenceLibraryApi client", () => {
  it("forwards every endpoint and builds Markdown export URLs", async () => {
    await referenceLibraryApi.getLibrary({ framework: "TPI" });
    await referenceLibraryApi.getCrosswalk("TPI");
    await referenceLibraryApi.getCrosswalk();
    await referenceLibraryApi.getEuTaxonomy({ objective: "CCM" });
    await referenceLibraryApi.buildEuTaxSchemaDraft(516);
    await referenceLibraryApi.installEuTaxSchema(516);
    await referenceLibraryApi.addCustomIndicator({
      code: "CUST-1",
      fw: "CUSTOM",
      domain: "Climate",
      pillar: "Custom",
      name: "Custom check",
    });
    await referenceLibraryApi.listCanvasTemplates();
    await referenceLibraryApi.validateCanvas("fw_1", 1, { nodes: [], edges: [] });
    await referenceLibraryApi.compareParadigms("fw_1", 1, { ambition: 80 }, 0);
    await referenceLibraryApi.whatIf("fw_1", "isin_1", { ambition: 90 });

    expect(typedApi.GET).toHaveBeenCalledTimes(5);
    expect(typedApi.POST).toHaveBeenCalledTimes(6);
    expect(referenceLibraryApi.specMdUrl("fw_1", 2)).toContain("/api/design-studio/frameworks/fw_1/spec.md?version=2");
    expect(referenceLibraryApi.specMdUrl("fw_1")).toContain("/api/design-studio/frameworks/fw_1/spec.md");
    expect(referenceLibraryApi.reportMdUrl("fw_1", "isin_1")).toContain("/api/design-studio/frameworks/fw_1/companies/isin_1/report.md");
  });
});
