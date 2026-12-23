// flat-panes: a process step that waits on a person is the one framed box (data-box="decision"); the others are plain.
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { ProcessFlow } from "../src/pages/ProcessHub";
import type { Process } from "../src/lib/processes";
import type { StewardshipFlow } from "../src/types";

const process: Process = {
  id: "p1", title: "Test process", cadence: "Monthly", outcome: "Done",
  steps: [
    { tab: "a", label: "Needs a person", does: "Waits", stage: "s1" },
    { tab: "b", label: "Nothing to do", does: "Idle" },
  ],
};
const flow = {
  stream: { stream_id: "x", name: "x" }, data_note: "", edges: [],
  stages: [{ id: "s1", number: 1, title: "S1", layer: "house", summary: "", status: "live", metrics: [], decisions: [{ kind: "escalation", decision: null }] }],
} as unknown as StewardshipFlow;

afterEach(cleanup);

describe("ProcessFlow steps", () => {
  it("frames only the step that waits on a person", () => {
    const { container } = render(<ProcessFlow p={process} runs={[]} flow={flow} activity={null} foldable={false} />);
    const steps = [...container.querySelectorAll("button.hub-step")];
    expect(steps).toHaveLength(2);
    expect(steps[0].getAttribute("data-box")).toBe("decision");
    expect(steps[1].hasAttribute("data-box")).toBe(false);
  });
});
