// The framework choice helpers of spec design-studio-part2, slice 8. The page itself is Plan Assessments again: TransitionWorkbenchScreens.test.tsx.
import { describe, expect, it } from "vitest";
import { companyScreenHref, liveFrameworks } from "../src/lib/frameworkAssess";
import type { FrameworkSummary } from "../src/lib/frameworks";

const summary = (framework_id: string, name: string, live_version: number | null) => ({ framework_id, name, live_version }) as FrameworkSummary;
const FRAMEWORKS = [summary("fw_f2", "F2 test", 1), summary("fw_climate_transition", "Climate transition", 1), summary("fw_draft", "Only a draft", null)];

describe("framework choice helpers", () => {
  it("lists live frameworks with Climate transition first, then by name", () => {
    expect(liveFrameworks([...FRAMEWORKS]).map((f) => f.framework_id)).toEqual(["fw_climate_transition", "fw_f2"]);
  });
  it("keeps Climate transition out of the company address", () => {
    expect(companyScreenHref("a b", "fw_climate_transition")).toBe("#/transition/company/a%20b");
    expect(companyScreenHref("x", "fw_f2", "actions")).toBe("#/transition/company/x?tab=actions&fw=fw_f2");
  });
});
