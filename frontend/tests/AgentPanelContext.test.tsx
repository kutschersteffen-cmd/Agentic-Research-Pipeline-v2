// The `Ask about …` buttons hand the page's context to the Ask tab (spec agent-panel D2; spec context-panel, decision 7).
import { describe, expect, it } from "vitest";
import { askContext } from "../src/lib/askContext";

describe("the Ask about buttons", () => {
  it("the workspace hubs: the router's name of each workspace", () => {
    // The workspace pages' head button now opens the Ask drawer, which sends the page's context (app-a1b-layout AC-48..55).
    const seen = (["transitionIntel", "rdLab", "dataHub"] as const).map((id) => askContext(`#/${id}`, "x").context.workspace);
    expect(seen).toEqual(["transition", "rd_lab", "data_hub"]);
  });
});
