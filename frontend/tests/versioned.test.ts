import { expect, it } from "vitest";
import { versioned } from "../src/lib/argusStart";

it("names a schema's version once", () => {
  expect(versioned("Capex", 2)).toBe("Capex v2");
  expect(versioned("Electrification value chain v1", 1)).toBe("Electrification value chain v1");
  expect(versioned("Electrification value chain v1", 2)).toBe("Electrification value chain v1 v2");
  expect(versioned("Capex", undefined)).toBe("Capex");
});
