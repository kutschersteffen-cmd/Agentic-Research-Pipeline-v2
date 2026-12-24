import { describe, expect, it } from "vitest";
import { checkReason } from "../src/features/stewardiq/proxybeacon/reviews";
import type { TraceEntry } from "../src/features/stewardiq/proxybeacon/votes";

const entry = (reason: string, outcome = "fired"): TraceEntry => ({ issue_id: "board.overboarding.non_executive", rule_id: "board.overboarding.non_executive", outcome, reason } as TraceEntry);

describe("the reason of a check, written as the Proxy Desk names the facts", () => {
  it("names a key that is an ordinary word as well as one with an underscore", () => {
    expect(checkReason(entry("mandates 2 is within the limit 5", "passed"))).toBe("Board seats, this company included 2 is within the limit 5");
    expect(checkReason(entry("auditor_tenure_years 37 is above the limit 20"))).toBe("Years with the same auditor 37 is above the limit 20");
  });
});
