// @vitest-environment jsdom
// The workbench shell (spec research-workbench, slice 1): the rail, the list pane, the area of a route, the palette's list and the pieces
// later slices use.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { Rail } from "../src/components/workbench/Rail";
import { ListPane } from "../src/components/workbench/ListPane";
import { DotStepper } from "../src/components/workbench/DotStepper";
import { KeyFigures } from "../src/components/workbench/KeyFigures";
import { FilterButton } from "../src/components/workbench/FilterButton";
import { CommandPalette } from "../src/components/CommandPalette";
import { paletteItems } from "../src/lib/commandPalette";
import { areaOf } from "../src/lib/workbench";
import { redirectHash } from "../src/lib/nav";
import { moreButton, openMore } from "./more";
import { typeAndPick } from "./pick";

afterEach(cleanup);
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));

const rail = (hash: string, inbox: number | null = null, onPanel = () => {}, phone = false) =>
  render(<Rail hash={hash} inbox={inbox} panelShown onPanel={onPanel} onToggleLeft={() => {}} phone={phone} />);

describe("the rail (AC-1, AC-2, AC-9)", () => {
  it("holds only the workspaces, each with its name, and More with everything else", () => {
    rail("#/argus");
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getAllByRole("link").map((a) => a.textContent || a.getAttribute("aria-label"))).toEqual(["ARP", "Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]);
    expect(within(nav).getAllByRole("button").map((b) => b.textContent)).toEqual(["More"]);
    const list = openMore();
    expect(within(list).getAllByRole("link").map((a) => a.textContent)).toEqual(["Home", "Inbox", "Companies", "Portfolios", "Agent ARP"]);
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(["Theme", "Account", "Workspace pane", "Panel"]);
  });

  it("More closes on a choice, on Escape and on a press beside it, and gets the focus back", () => {
    const onPanel = vi.fn();
    rail("#/argus", null, onPanel);
    const more = screen.getByRole("button", { name: "More" });
    const list = () => screen.queryByRole("group", { name: "More" });
    fireEvent.click(within(openMore()).getByRole("button", { name: "Panel" }));
    expect(onPanel).toHaveBeenCalledTimes(1);
    expect([list(), document.activeElement]).toEqual([null, more]);
    fireEvent.click(within(openMore()).getByRole("link", { name: "Portfolios" }));
    expect(list()).toBeNull();
    openMore();
    fireEvent.keyDown(document, { key: "Escape" });
    expect([list(), document.activeElement]).toEqual([null, more]);
    openMore();
    fireEvent.pointerDown(document.body);
    expect(list()).toBeNull();
  });

  it("marks More while the page on screen is one of its own", () => {
    rail("#/portfolios");
    expect(screen.getByRole("button", { name: "More" }).getAttribute("aria-current")).toBe("true");
    cleanup();
    rail("#/argus");
    expect(screen.getByRole("button", { name: "More" }).hasAttribute("aria-current")).toBe(false);
  });

  it("marks exactly one link as the current page, none on an unknown route, never the logo", () => {
    for (const [hash, name] of [["#/home", "Home"], ["#/argus", "Argus View"], ["#/stewardiq/companies", "StewardIQ"], ["#/argus/runs", "Argus View"], ["#/emergingThemes", "Theme Lab"], ["#/transition/workbench", "Design Studio"]]) {
      const { unmount } = rail(hash);
      openMore();
      const current = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
      expect(current.map((a) => a.getAttribute("aria-label")), hash).toEqual([name]);
      unmount();
    }
    rail("#/whatif2");
    openMore();
    expect(screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page")).toEqual([]);
  });

  it("has the panel's switch in the menu of a phone, which has no keys for it", () => {
    const onPanel = vi.fn();
    rail("#/home", null, onPanel, true);
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    fireEvent.click(screen.getByRole("button", { name: "Panel" }));
    expect(onPanel).toHaveBeenCalledOnce();
    expect(screen.queryByRole("group", { name: "All areas" })).toBeNull();
  });

  it("draws the logo as the flat Orb mark", () => {
    rail("#/home");
    const link = screen.getByRole("link", { name: "ARP home" });
    const svg = link.querySelector("svg")!;
    expect([svg.getAttribute("width"), svg.getAttribute("height")]).toEqual(["16", "16"]);
    expect(svg.getAttribute("class")).toBe("arp-mark");
    expect(link.textContent).toBe("ARP");
  });

  it("shows the Inbox count from 1 up, on More and in its list, and whether the panel is open", () => {
    rail("#/home", 4);
    expect(screen.getByRole("button", { name: "More, 4 in the Inbox" }).textContent).toBe("More4");
    const list = openMore();
    expect(within(list).getByRole("link", { name: /^Inbox/ }).textContent).toBe("Inbox4");
    expect(within(list).getByRole("button", { name: "Panel" }).getAttribute("aria-pressed")).toBe("true");
    cleanup();
    rail("#/home", null);
    expect(screen.getByRole("button", { name: "More" }).textContent).toBe("More");
    expect(within(openMore()).getByRole("link", { name: "Inbox" }).textContent).toBe("Inbox");
  });

  it("keeps top-level workspaces in the rail while ListPane renders the active workspace screens", () => {
    rail("#/argus/run/r1");
    expect(screen.queryByRole("group", { name: "Argus View screens" })).toBeNull();
    cleanup();
    render(<ListPane workspace="argus" hash="#/argus/run/r1" onPick={() => {}} />);
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(within(pane).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Argus View", "Overview", "New extraction", "Progress", "Open reviews", "Run history", "Inspector", "Research Desk",
    ]);
  });

  it("Menu holds every area the phone bar does not show, and closes on Escape and on a choice", () => {
    rail("#/argus", null, () => {}, true);
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getAllByRole("link").map((a) => a.getAttribute("aria-label"))).toEqual(["Home", "Inbox", "Agent ARP"]);
    expect(within(nav).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Menu", "Account", "Workspace pane"]);
    const button = screen.getByRole("button", { name: "Menu" });
    expect(button.getAttribute("data-here")).toBe("true"); // the page on screen is one of them
    fireEvent.click(button);
    const menu = () => screen.queryByRole("group", { name: "All areas" });
    expect(within(menu()!).getAllByRole("link").map((a) => a.textContent)).toEqual(["Companies", "Portfolios", "Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(menu()).toBeNull();
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    fireEvent.click(within(menu()!).getByRole("link", { name: "Portfolios" }));
    expect(menu()).toBeNull();
  });

  it("opens the account popover with the signed-in line, and Escape closes it", () => {
    rail("#/home");
    expect(screen.queryByRole("group", { name: "Account" })).toBeNull();
    const account = within(openMore()).getByRole("button", { name: "Account" });
    account.focus();
    fireEvent.click(account);
    expect(document.activeElement).toBe(moreButton());
    expect(screen.getByRole("group", { name: "Account" })).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("group", { name: "Account" })).toBeNull();
  });
});

describe("the list of More", () => {
  it("closes when the focus leaves it, and not on a move inside it", () => {
    rail("#/home");
    const list = openMore();
    within(list).getByRole("button", { name: "Theme" }).focus();
    within(list).getByRole("button", { name: "Panel" }).focus();
    expect(screen.queryByRole("group", { name: "More" })).toBeTruthy();
    act(() => screen.getByRole("link", { name: "Argus View" }).focus());
    expect(screen.queryByRole("group", { name: "More" })).toBeNull();
  });
});

describe("areaOf", () => {
  it("names the research objects and the workspaces, with their old addresses", () => {
    const area = (h: string) => areaOf(h);
    expect([area("#/home"), area("#/inbox"), area("#/companies/RWE/ledger"), area("#/portfolios"), area("#/agent/ask/a1")]).toEqual(["home", "inbox", "companies", "portfolios", "agent"]);
    expect([area("#/argus/new"), area("#/backgroundAgents"), area("#/theme/R1"), area("#/taxonomy/theme/x"), area("#/proxybeacon"), area("#/stewardship/review"), area("#/transition/plans"), area("#/dataHub")])
      .toEqual(["argus", "agent", "rdLab", "rdLab", "stewardiq", "stewardiq", "transitionIntel", "dataHub"]);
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
    expect(within(pane).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent)).toEqual(["New extraction"]);
  });

  it("tells the shell when a link is followed", () => {
    const onPick = vi.fn();
    render(<ListPane workspace="argus" hash="#/argus/desk" onPick={onPick} />);
    fireEvent.click(screen.getByRole("link", { name: "Run history" }));
    expect(onPick).toHaveBeenCalled();
  });
});

describe("the palette's list (AC-6, AC-7)", () => {
  const items = paletteItems([{ label: "Needs you", href: "#/review" }, { label: "Feeds", href: "#/feeds" }], []);
  it("lists the four actions first, going to their new pages", () => {
    expect(items.slice(0, 4)).toEqual([
      { label: "Start extraction", href: "#/argus/new" }, { label: "New theme", href: "#/rdLab/graph" },
      { label: "Match companies", href: "#/rdLab/companies" }, { label: "New note", href: "#/agent" }]);
  });
  it("sends each old name to the page that does its job now", () => {
    const href = (list: typeof items, label: string) => list.filter((i) => i.label === label).map((i) => i.href);
    expect(href(items, "Needs you")).toEqual(["#/inbox"]);
    expect(href(items, "Company ledger")).toEqual(["#/companies"]);
    expect(href(items, "Portfolio analytics")).toEqual(["#/portfolios"]);
    expect(href(items, "Walkthrough")).toEqual(["#/argus/inspector"]);
    expect(href(items, "Inspector")).toEqual(["#/argus/inspector"]);
    expect(href(items, "Define theme")).toEqual(["#/rdLab/graph"]);
    expect(href(items, "Presentations & Reports")).toEqual(["#/agent?mode=presentation"]);
    expect(href(items, "RFP Answers")).toEqual(["#/agent?mode=rfp"]);
    expect(href(items, "Feeds")).toEqual(["#/feeds"]);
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

  it("KeyFigures shows a dash and no button for a figure without a value", () => {
    const onOpen = vi.fn();
    render(<KeyFigures figures={[{ label: "Revenue", value: "1.2 bn", onOpen }, { label: "Capex", value: "", onOpen }]} />);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "1.2 bn" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".key-figures")!.textContent).toContain("Capex—");
  });

  it("FilterButton chooses from a list, shows a chip and removes it", async () => {
    const onChange = vi.fn();
    const groups = (value: string | null) => [{ name: "Sector", options: [{ value: "D", label: "Electricity" }, { value: "C", label: "Manufacturing" }], value, onChange }];
    const { rerender } = render(<FilterButton groups={groups(null)} />);
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    await typeAndPick(screen.getByLabelText("Sector"), "ele", "Electricity");
    expect(onChange).toHaveBeenCalledWith("D");
    rerender(<FilterButton groups={groups("D")} />);
    expect(screen.getByText(/Sector: Electricity/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove Sector: Electricity" }));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });
});
