// Landing (spec linear-a-brand, slice 2): the review link with its count, the signed-in name, the black hole and its state, the workspace row, Enter.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import type { RunManifest } from "../src/types";

const hub = vi.hoisted(() => ({ runs: null as RunManifest[] | null, waiting: null as number | null, me: null as { name: string } | null }));
vi.mock("../src/lib/hubData", () => ({ useRuns: () => ({ runs: hub.runs }) }));
vi.mock("../src/lib/useInbox", () => ({ useNeedsYouCount: () => hub.waiting })); // the Inbox's count, the one the rail shows
vi.mock("../src/lib/reviewer", () => ({ useMe: () => hub.me }));
import { Landing } from "../src/pages/Landing";

const run = (status: string) => ({ run_id: status, status }) as unknown as RunManifest;
const norm = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();

afterEach(() => {
  cleanup();
  hub.runs = null;
  hub.waiting = null;
  hub.me = null;
  window.location.hash = "";
});

describe("Landing", () => {
  it("links Review what waits to the Inbox, with the count from 1 up (AC-12, AC-14a, AC-14b)", () => {
    hub.waiting = 11;
    const first = render(<Landing />);
    const link = first.container.querySelector(".landing-needs")!;
    expect(link.getAttribute("href")).toBe("#/inbox");
    expect(norm(link)).toBe("Review what waits 11 →");
    first.unmount();
    for (const none of [0, null]) {
      hub.waiting = none;
      const again = render(<Landing />);
      expect(norm(again.container.querySelector(".landing-needs"))).toBe("Review what waits →");
      again.unmount();
    }
  });

  it("has no status pill or promises (AC-13)", () => {
    const { container } = render(<Landing />);
    expect(container.querySelector(".landing-pill, [data-orb-mode]")).toBeNull();
    expect(container.textContent).not.toContain("01 · Plan");
    expect(container.querySelector("main a.landing-open")?.getAttribute("href")).toBe("#/home");
  });

  it("names the signed-in user, but not the loopback dev user", () => {
    hub.me = { name: " analyst1 " };
    const first = render(<Landing />);
    expect(norm(first.container.querySelector("header"))).toContain("Signed in as analyst1");
    first.unmount();
    hub.me = { name: "dev" };
    const second = render(<Landing />);
    expect(norm(second.container.querySelector("header"))).not.toContain("Signed in as");
  });

  it("links the five workspaces in order, each with a 28 px line icon (AC-19)", () => {
    const { container } = render(<Landing />);
    const ws = [...container.querySelectorAll(".landing-ws a")];
    expect(ws.map((a) => [a.getAttribute("href"), norm(a.querySelector("b"))])).toEqual([
      ["#/argus", "Argus View"],
      ["#/rdLab", "Theme Lab"],
      ["#/stewardiq", "StewardIQ"],
      ["#/transition/workbench", "Design Studio"],
      ["#/dataHub", "Data Hub"],
    ]);
    expect(ws.every((a) => a.querySelector("svg")?.getAttribute("width") === "28")).toBe(true);
  });

  it("shows the black hole at rest while nothing runs and nothing waits, with no flat Orb (black-hole-orb AC-13)", () => {
    hub.runs = [run("done")];
    const { container } = render(<Landing />);
    const hole = container.querySelectorAll("div.black-hole");
    expect(hole).toHaveLength(1);
    expect(hole[0].getAttribute("data-state")).toBe("rest");
    expect(hole[0].getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector("svg.flat-orb")).toBeNull();
  });

  it("shows work when a run is active and wait when something waits; work wins (black-hole-orb AC-14 to AC-16b)", () => {
    const stateOf = () => {
      const { container, unmount } = render(<Landing />);
      const state = container.querySelector(".black-hole")!.getAttribute("data-state");
      unmount();
      return state;
    };
    hub.waiting = 11;
    hub.runs = [run("done")];
    expect(stateOf()).toBe("wait");
    hub.runs = null; // no answer yet, or the first one failed
    expect(stateOf()).toBe("wait");
    hub.runs = [run("running")];
    expect(stateOf()).toBe("work");
    hub.waiting = null;
    expect(stateOf()).toBe("work");
    hub.runs = [run("pending")];
    hub.waiting = 0;
    expect(stateOf()).toBe("work");
    hub.runs = [run("done")];
    expect(stateOf()).toBe("rest");
  });

  it("opens Home on Enter only when nothing has the focus (AC-20)", () => {
    const { container } = render(<Landing />);
    const link = container.querySelector<HTMLElement>(".landing-needs")!;
    link.focus();
    fireEvent.keyDown(link, { key: "Enter" });
    expect(window.location.hash).toBe("");
    link.blur();
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect(window.location.hash).toBe("#/home");
  });
});
