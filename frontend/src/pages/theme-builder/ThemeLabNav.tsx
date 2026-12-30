import { PaneGroup, PaneRow } from "../../components/workbench/PaneRows";
import { ResearchNav, ResearchSteps } from "../../features/rd_lab/research/ResearchNav";
import { RisksNav } from "../../features/rd_lab/risks/RisksNav";
import type { WorkspaceState } from "../../lib/runningNow";
import { useWorkspaceStates } from "../../lib/useInbox";
import { isNotFound } from "../../lib/apiError";
import { PAGES, companiesHref, graphHref, machineHref, searchHref, type Address, type Page, type ThemeRef } from "./address";
import { lastTheme } from "./lastTheme";
import { refOf, useThemeState, type ThemeState } from "./themeApi";

interface PageState extends WorkspaceState {
  /** The theme has got this far: the page has a link. */
  reached: boolean;
  /** Single things to decide there, shown as a number. */
  count?: number;
}

/** How far a theme is, page by page. A failed or stopped run waits for the person. */
function pageStates(t: ThemeState | null): Record<Page, PageState> {
  const building = t?.build.state === "running";
  const approved = t?.status === "approved";
  const drawn = !!t && t.boxes > 0 && !building;
  const run = t?.run_status;
  const going = run === "pending" || run === "running";
  const broken = run === "failed" || run === "cancelled";
  const unclear = t?.ratings.unclear ?? 0;
  const toCheck = !!t?.run_id && !going && !broken && unclear === 0 && t.ratings.state !== "approved";
  return {
    machine: { reached: true, waiting: t?.build.state === "failed" ? 1 : drawn && !approved ? t.boxes_open || 1 : approved && t.next_step === "machine" ? 1 : 0, running: building ? 1 : 0, count: approved ? 0 : t?.boxes_open },
    companies: { reached: approved, waiting: t?.next_step === "companies" ? 1 : 0, running: 0 },
    search: { reached: approved, waiting: broken ? 1 : t?.run_id && !going ? unclear + t.new_filings + (toCheck ? 1 : 0) : 0, running: going ? 1 : 0, count: going ? 0 : unclear },
  };
}

const HREF: Record<Page, (ref: ThemeRef | null) => string> = { machine: machineHref, companies: companiesHref, search: (ref) => searchHref(ref) };

/** What the pane shows of the theme `ref`: its steps once it is read, only links to them until then or when the read failed, nothing when it does not exist. */
export const paneTheme = (ref: ThemeRef | null, { data, error }: { data?: ThemeState; error: unknown }) =>
  ({ theme: (ref && data) ?? null, unread: ref && !data && !isNotFound(error) ? ref : null });

/** The pane on a page of Theme Lab about all themes, such as Theme Radar: with the theme that was open last. */
export function LastThemeNav(props: { onRadar?: boolean; onPick?: () => void }) {
  const last = lastTheme();
  return <ThemeLabNav {...props} {...paneTheme(last, useThemeState(last, "all themes"))} />;
}

/** Theme Lab's left pane: the Overview, and the three pages of the theme that is open.
 * A page the theme has not reached is shown without a link, unless it is the open page.
 * `unread`: the theme that is open but not read yet, so nobody knows how far it is: every page has its link.
 * `onRadar`: the Theme Radar is open; it belongs to the Overview, so that link is marked, but not as the open page. */
export function ThemeLabNav({ address, theme = null, unread = null, onRadar = false, onPick }: { address?: Address; onRadar?: boolean; theme?: ThemeState | null; unread?: ThemeRef | null; onPick?: () => void }) {
  const pages = pageStates(theme);
  const stateOf = useWorkspaceStates();
  const ref = theme ? refOf(theme) : unread;
  const here = address?.screen;
  return (
    <nav className="wb-list" aria-label="Theme Lab" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick?.()}>
      <div className="wb-list-body">
        <h2 className="wb-name">Theme Lab</h2>
        <PaneGroup title="All themes">
          <PaneRow name="Overview" to="#/rdLab" state={stateOf("rdLab", "#/rdLab")} current={here === "start" ? "page" : onRadar && "true"} />
          <ResearchNav />
        </PaneGroup>
        <ResearchSteps />
        <RisksNav />
        <PaneGroup title="Theme" add={{ href: graphHref("choose"), label: "New theme graph" }}>
          {PAGES.map(([page, label], i) => {
            const { reached, count, ...state } = pages[page];
            return <PaneRow key={page} name={`${i + 1}. ${label}`} to={reached || unread || here === page ? HREF[page](ref) : null} count={count || null} state={state} current={here === page && "page"} />;
          })}
        </PaneGroup>
      </div>
    </nav>
  );
}
