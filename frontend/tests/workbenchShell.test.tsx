// @vitest-environment jsdom
// The workbench shell (spec research-workbench, slice 1): the rail, the list pane, the area of a route, the palette's list and the pieces
// later slices use.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { Rail } from "../src/components/workbench/Rail";
import { ListPane } from "../src/components/workbench/ListPane";
import { DotStepper } from "../src/components/workbench/DotStepper";
import { KeyFigures } from "../src/components/workbench/KeyFigures";
import { FilterButton } from "../src/components/workbench/FilterButton";
import { CommandPalette } from "../src/components/CommandPalette";
import { paletteItems } from "../src/lib/commandPalette";
import { areaOf } from "../src/lib/workbench";
import { redirectHash } from "../src/lib/nav";

afterEach(cleanup);
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));

const rail = (hash: string, inbox: number | null = null, onPanel = () => {}) =>
  render(<Rail hash={hash} inbox={inbox} onSearch={() => {}} panelShown onPanel={onPanel} />);

describe("the rail (AC-1, AC-2, AC-9)", () => {
  it("has the links and buttons in order, each named", () => {
    rail("#/home");
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getAllByRole("link").map((a) => a.getAttribute("aria-label"))).toEqual(
      ["ARP home", "Home", "Inbox", "Companies", "Portfolios", "Notes & reports", "Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]);
    expect(within(nav).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Search", "Theme", "Account", "Panel"]);
    for (const a of within(nav).getAllByRole("link")) expect(a.getAttribute("title")).toBe(a.getAttribute("aria-label"));
  });

  it("marks exactly one link as the current page, none on an unknown route, never the logo", () => {
    for (const [hash, name] of [["#/home", "Home"], ["#/argus", "Argus View"], ["#/issuer360", "StewardIQ"], ["#/argus/runs", "Argus View"], ["#/emergingThemes", "Theme Lab"], ["#/definitions/extraction", "Design Studio"]]) {
      const { unmount } = rail(hash);
      const current = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
      expect(current.map((a) => a.getAttribute("aria-label")), hash).toEqual([name]);
      unmount();
    }
    rail("#/whatif2");
    expect(screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page")).toEqual([]);
  });

  it("draws the logo as the flat Orb mark and the name ARP", () => {
    rail("#/home");
    const link = screen.getByRole("link", { name: "ARP home" });
    const svg = link.querySelector("svg")!;
    expect([svg.getAttribute("width"), svg.getAttribute("height")]).toEqual(["16", "16"]);
    expect(svg.getAttribute("class")).toBe("arp-mark");
    expect(link.textContent).toBe("ARP");
  });

  it("shows the Inbox count from 1 up, and the Panel button toggles with aria-expanded", () => {
    const onPanel = vi.fn();
    rail("#/home", 4, onPanel);
    expect(screen.getByRole("link", { name: /^Inbox/ }).textContent).toBe("Inbox4");
    expect(screen.getByRole("button", { name: "Panel" }).getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Panel" }));
    expect(onPanel).toHaveBeenCalled();
    cleanup();
    rail("#/home", null);
    expect(screen.getByRole("link", { name: "Inbox" }).textContent).toBe("Inbox");
  });

  it("keeps top-level workspaces in the rail while ListPane renders the active workspace screens", () => {
    rail("#/argus/run/r1");
    expect(screen.queryByRole("group", { name: "Argus View screens" })).toBeNull();
    cleanup();
    render(<ListPane workspace="argus" hash="#/argus/run/r1" onPick={() => {}} />);
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(within(pane).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Argus View", "Overview", "Extraction", "Glasbox", "Review", "Run history", "Inspector", "Research Desk", "Docs page",
    ]);
  });

  it("opens the account popover with the signed-in line, and Escape closes it", () => {
    rail("#/home");
    expect(screen.queryByRole("group", { name: "Account" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Account" }));
    expect(screen.getByRole("group", { name: "Account" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("group", { name: "Account" })).toBeNull();
  });
});

describe("areaOf", () => {
  it("names the research objects and the workspaces, with their old addresses", () => {
    const area = (h: string) => areaOf(h);
    expect([area("#/home"), area("#/inbox"), area("#/companies/RWE/data"), area("#/portfolios"), area("#/agent/ask/a1")]).toEqual(["home", "inbox", "companies", "portfolios", "agent"]);
    expect([area("#/argus/new"), area("#/backgroundAgents"), area("#/theme/R1"), area("#/taxonomy/theme/x"), area("#/proxybeacon"), area("#/stewardship/review"), area("#/transition/plans"), area("#/dataHub")])
      .toEqual(["argus", "argus", "rdLab", "rdLab", "stewardiq", "stewardiq", "transitionIntel", "dataHub"]);
    expect([area("#/review"), area("#/whatif2")]).toEqual([null, null]);
  });
});

describe("the rail's links", () => {
  it("#/inbox and #/portfolios are pages of their own (slices 2 and 4)", () => {
    expect([redirectHash("#/inbox"), redirectHash("#/portfolios"), redirectHash("#/portfolios/p1/holdings")]).toEqual([null, null, null]);
  });
});

describe("the list pane (AC-3)", () => {
  it("shows the workspace name as h2, the screens as links and no title for the group named like the workspace", () => {
    render(<ListPane workspace="argus" hash="#/argus/new" onPick={() => {}} />);
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(within(pane).getByRole("heading", { level: 2 }).textContent).toBe("Argus View");
    expect(within(pane).queryAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([]);
    expect(within(pane).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent)).toEqual(["Extraction"]);
  });

  it("tells the shell when a link is followed", () => {
    const onPick = vi.fn();
    render(<ListPane workspace="argus" hash="#/argus/desk" onPick={onPick} />);
    fireEvent.click(screen.getByRole("link", { name: "Run history" }));
    expect(onPick).toHaveBeenCalled();
  });
});

describe("the palette's list (AC-6, AC-7)", () => {
  const items = paletteItems([{ label: "Needs you", href: "#/review" }, { label: "Feeds", href: "#/feeds" }], [], new Set([1, 2]));
  it("lists the four actions first, going where slice 1 leaves them", () => {
    expect(items.slice(0, 4)).toEqual([
      { label: "Start extraction", href: "#/argus/new" }, { label: "New theme", href: "#/taxonomy" },
      { label: "Match companies", href: "#/theme" }, { label: "New note", href: "#/agent" }]);
  });
  it("sends New theme and Match companies to Theme Lab once slice 6 is on main", () => {
    expect(paletteItems([], [], new Set([1, 6])).slice(1, 3)).toEqual([{ label: "New theme", href: "#/rdLab/new" }, { label: "Match companies", href: "#/rdLab/match" }]);
  });
  it("sends each old name to its 'until then' address until its slice is on main, and then to the new one", () => {
    const href = (list: typeof items, label: string) => list.filter((i) => i.label === label).map((i) => i.href);
    expect(href(items, "Needs you")).toEqual(["#/inbox"]);
    expect(href(items, "Company ledger")).toEqual(["#/argus/ledger"]);
    expect(href(items, "Walkthrough")).toEqual(["#/argus/walkthrough"]);
    expect(href(items, "Inspector")).toEqual(["#/argus/inspector"]);
    expect(href(items, "Presentations & Reports")).toEqual(["#/reporting"]);
    expect(href(items, "Feeds")).toEqual(["#/feeds"]);
    const later = paletteItems([], [], new Set([1, 2, 3, 5, 6, 8]));
    expect(href(later, "Needs you")).toEqual(["#/inbox"]);
    expect(href(later, "Company ledger")).toEqual(["#/companies"]);
    expect(href(later, "Portfolio analytics")).toEqual(["#/portfolio-monitoring"]);
    expect(href(later, "Walkthrough")).toEqual(["#/argus/inspector"]);
    expect(href(later, "Define theme")).toEqual(["#/rdLab/new"]);
    expect(later.slice(0, 4).map((i) => i.href)).toEqual(["#/argus/new", "#/rdLab/new", "#/rdLab/match", "#/agent"]);
    expect(href(later, "Presentations & Reports")).toEqual(["#/agent?mode=presentation"]);
    expect(href(later, "RFP Answers")).toEqual(["#/agent?mode=rfp"]);
    expect(href(paletteItems([], []), "RFP Answers")).toEqual(["#/agent?mode=rfp"]); // slice 8 is on main
  });
});

describe("the palette (AC-7)", () => {
  it("puts the entry named exactly as typed first, and every entry is a link", () => {
    render(<CommandPalette items={[{ label: "Theme Builder results", href: "#/a" }, { label: "Theme Builder", href: "#/rdLab/match" }]} onClose={() => {}} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "theme builder" } });
    const options = screen.getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["Theme Builder", "Theme Builder results"]);
    expect(options[0].querySelector("a")?.getAttribute("href")).toBe("#/rdLab/match");
  });
});

describe("the pieces later slices use", () => {
  it("DotStepper is an ol of hub marks with the current step marked", () => {
    const { container } = render(<DotStepper steps={[{ label: "Describe", state: "done" }, { label: "Activities", state: "now" }, { label: "Check", state: "wait" }]} />);
    expect([...container.querySelectorAll("ol.dot-stepper > li")].map((li) => [li.textContent, li.getAttribute("aria-current"), li.querySelector(".hub-mark")?.className])).toEqual([
      ["Describe", null, "hub-mark hub-mark-done"], ["Activities", "step", "hub-mark hub-mark-now"], ["Check", null, "hub-mark hub-mark-wait"]]);
  });

  it("KeyFigures shows a dash and no Source link for a figure without a value", () => {
    const onSource = vi.fn();
    render(<KeyFigures figures={[{ label: "Revenue", value: "1.2 bn", onSource }, { label: "Capex", value: "", onSource }]} />);
    expect(screen.getAllByRole("link", { name: "Source" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("link", { name: "Source" }));
    expect(onSource).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".key-figures")!.textContent).toContain("Capex—");
  });

  it("FilterButton chooses with radios, shows a chip and removes it", () => {
    const onChange = vi.fn();
    const groups = (value: string | null) => [{ name: "Sector", options: [{ value: "D", label: "Electricity" }, { value: "C", label: "Manufacturing" }], value, onChange }];
    const { rerender } = render(<FilterButton groups={groups(null)} />);
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    fireEvent.click(screen.getByRole("radio", { name: "Electricity" }));
    expect(onChange).toHaveBeenCalledWith("D");
    rerender(<FilterButton groups={groups("D")} />);
    expect(screen.getByText(/Sector: Electricity/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove Sector: Electricity" }));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });
});
