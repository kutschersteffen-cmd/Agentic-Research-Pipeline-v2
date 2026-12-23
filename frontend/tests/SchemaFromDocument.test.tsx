// Schema from a document (spec schema-from-document): where a draft goes back to once it is opened.
import { describe, expect, it } from "vitest";
import { returnAddress } from "../src/features/data_hub/definitions/schemaEdit";

describe("returnAddress", () => {
  it("adds schema and draft to the query of an address in this app", () => {
    expect(returnAddress("#/a/b", "sch_x", "sdr_1")).toBe("/a/b?schema=sch_x&draft=sdr_1");
    expect(returnAddress("/a/b?step=2&schema=old", "sch_x", "sdr_1")).toBe("/a/b?step=2&schema=sch_x&draft=sdr_1");
  });

  it("refuses anything that is not an address in this app", () => {
    expect(returnAddress(null, "sch_x", "sdr_1")).toBeNull();
    expect(returnAddress("https://example.com/x", "sch_x", "sdr_1")).toBeNull();
    expect(returnAddress("//example.com", "sch_x", "sdr_1")).toBeNull();
  });
});
