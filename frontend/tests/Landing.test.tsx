// Landing (spec linear-a-brand, slice 2): the review link with its count, the signed-in name, the flat Orb, the workspace row, Enter.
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

  it("has no status pill, promises or canvas (AC-13)", () => {
    const { container } = render(<Landing />);
    expect(container.querySelector(".landing-pill, canvas, [data-orb-mode]")).toBeNull();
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
      ["#/transitionIntel", "Design Studio"],
      ["#/dataHub", "Data Hub"],
    ]);
    expect(ws.every((a) => a.querySelector("svg")?.getAttribute("width") === "28")).toBe(true);
  });

  it("draws the flat Orb: 8 rings at 340 px, still and ink while nothing runs (AC-15, AC-16)", () => {
    hub.runs = [run("done")];
    const { container } = render(<Landing />);
    const orb = container.querySelector("svg.flat-orb")!;
    expect(orb.getAttribute("width")).toBe("340");
    expect(orb.querySelectorAll(":scope > g.ring")).toHaveLength(8);
    expect(orb.classList.contains("work")).toBe(false);
    expect(orb.innerHTML).not.toContain("--arp-run");
    expect(orb.querySelector('circle[r="5"]')?.getAttribute("fill")).toBe("var(--arp-ink)");
  });

  it("shows two agent dots and halos in the run colour while a run is active (AC-17)", () => {
    hub.runs = [run("running")];
    const { container } = render(<Landing />);
    const orb = container.querySelector("svg.flat-orb")!;
    expect(orb.classList.contains("work")).toBe(true);
    expect(orb.querySelectorAll('circle[r="5"][fill="var(--arp-run)"]')).toHaveLength(2);
    const halos = orb.querySelectorAll('circle[r="8"][fill="var(--arp-run)"]');
    expect(halos).toHaveLength(2);
    expect(halos[0].getAttribute("opacity")).toBe("0.22");
    expect(orb.querySelector('circle[r="5"][fill="var(--arp-ink)"]')).not.toBeNull();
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
