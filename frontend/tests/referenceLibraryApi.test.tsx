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
  it("forwards every endpoint", async () => {
    await referenceLibraryApi.getLibrary({ framework: "TPI" });
    await referenceLibraryApi.getCrosswalk("TPI");
    await referenceLibraryApi.getCrosswalk();
    await referenceLibraryApi.getEuTaxonomy({ objective: "CCM" });
    await referenceLibraryApi.installEuTaxSchema(516);

    expect(typedApi.GET).toHaveBeenCalledTimes(4);
    expect(typedApi.POST).toHaveBeenCalledTimes(1);
  });
});
