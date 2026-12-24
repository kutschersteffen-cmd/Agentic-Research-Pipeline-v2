import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Icon, PageIcon, RunIcon } from "../src/components/Icon";
import { StatusPill } from "../src/components/StatusPill";
import { taskIcon } from "../src/lib/icons";

afterEach(cleanup);

describe("Icon", () => {
  it("stands beside its word and stays out of the button's name", () => {
    render(<button type="button"><Icon name="Save" />Save</button>);
    const button = screen.getByRole("button", { name: "Save" });
    expect(button.querySelector("svg.icon")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("draws nothing for a page or a run type without an icon", () => {
    const { container } = render(<><PageIcon page="No such page" /><RunIcon type="no_such_type" /></>);
    expect(container.innerHTML).toBe("");
  });

  it("shows a status with its icon, or with the square alone when it has none", () => {
    render(<><StatusPill status="partially_completed" role="status" /><StatusPill status="draft" /></>);
    expect(screen.getByRole("status").textContent).toBe("partially completed");
    expect(screen.getByRole("status").querySelector("svg.icon")).toBeTruthy();
    expect(screen.getByText("draft").querySelector("svg")).toBeNull();
  });

  it("knows what an Inbox task is about by its id, and has an icon for any other", () => {
    expect(taskIcon("items:discovered_document:run_1")).toBe("Document");
    expect(taskIcon("steward:triage_item:capture:a1")).toBe("Voice");
    expect(taskIcon("steward:other:1")).toBe("Engagement");
    expect(taskIcon("something:new")).toBe("Note");
  });
});
