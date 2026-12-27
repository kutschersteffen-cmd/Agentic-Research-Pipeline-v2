import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Icon, PageIcon, RunIcon } from "../src/components/Icon";
import { StatusPill } from "../src/components/StatusPill";
import { PAGE_ICONS, pageColor, taskIcon } from "../src/lib/icons";
import { sidebarGroupsFor } from "../src/lib/sidebar";
import { WORKSPACES } from "../src/lib/processes";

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

  it("has a colour for every page with an icon in a workspace pane, never the one of the page above", () => {
    for (const w of WORKSPACES) {
      const pages = sidebarGroupsFor(w).flatMap((g) => g.links.map(([, label]) => label)).filter((label) => PAGE_ICONS[label] && !(w.id === "rdLab" && label === "Companies"));
      const colors = pages.map(pageColor);
      expect(colors.every(Boolean), `${w.name}: ${pages.filter((page) => !pageColor(page))}`).toBe(true);
      colors.slice(1).forEach((color, i) => expect(color, `${w.name}, ${pages[i + 1]}`).not.toBe(colors[i]));
    }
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
