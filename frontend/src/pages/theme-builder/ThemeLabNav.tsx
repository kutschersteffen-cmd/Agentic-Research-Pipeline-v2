import { PaneGroup, PaneRow } from "../../components/workbench/PaneRows";
import type { WorkspaceState } from "../../lib/runningNow";
import { useWorkspaceStates } from "../../lib/useInbox";
import { STEPS, graphHref, overviewHref, stepHref, type Address, type Step } from "./address";
import { refOf, type ThemeState } from "./themeApi";

interface StepState extends WorkspaceState {
  /** The theme has got this far: the step has a link. */
  reached: boolean;
  /** Single things to decide there, shown as a number. */
  count?: number;
}

/** How far a theme is, step by step. A failed or stopped run waits for the person. */
function stepStates(t: ThemeState | null): Record<Step, StepState> {
  const building = t?.build.state === "running";
  const approved = t?.status === "approved";
  const drawn = !!t && t.boxes > 0 && !building;
  const run = t?.run_status;
  const going = run === "pending" || run === "running";
  const broken = run === "failed" || run === "cancelled";
  const unclear = t?.ratings.unclear ?? 0;
  const toCheck = !!t?.run_id && !going && !broken && unclear === 0 && t.ratings.state !== "approved";
  return {
    graph: { reached: true, waiting: t?.build.state === "failed" ? 1 : 0, running: building ? 1 : 0 },
    activities: { reached: drawn || approved, waiting: drawn && !approved ? t.boxes_open || 1 : 0, running: 0, count: approved ? 0 : t?.boxes_open },
    schema: { reached: approved, waiting: 0, running: 0 },
    companies: { reached: approved, waiting: broken ? 1 : t?.run_id && !going ? unclear + t.new_filings : 0, running: going ? 1 : 0, count: going ? 0 : unclear },
    results: { reached: approved && !!t.run_id, waiting: toCheck ? 1 : 0, running: 0 },
  };
}

/** Theme Lab's left pane: Themes & Radar, and the five steps of the theme that is open. Theme Radar and Drivers show it without an address.
 * A step the theme has not reached is shown without a link, unless it is the open page.
 * `onRadar`: the Theme Radar is open; it belongs to Themes & Radar, so that link is marked, but not as the open page. */
export function ThemeLabNav({ address, theme = null, onRadar = false, onPick }: { address?: Address; onRadar?: boolean; theme?: ThemeState | null; onPick?: () => void }) {
  const steps = stepStates(theme);
  const stateOf = useWorkspaceStates();
  const ref = theme && refOf(theme);
  const here = address?.screen;
  return (
    <nav className="wb-list" aria-label="Theme Lab" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick?.()}>
      <div className="wb-list-body">
        <h2 className="wb-name">Theme Lab</h2>
        <PaneGroup title="All themes">
          <PaneRow name="Themes & Radar" to="#/rdLab" state={stateOf("rdLab", "#/rdLab")} current={here === "start" ? "page" : onRadar && "true"} />
        </PaneGroup>
        <PaneGroup title="Theme" add={{ href: graphHref("choose"), label: "New theme graph" }}>
          <PaneRow name="Overview" to={theme || here === "overview" ? overviewHref(ref) : null} current={here === "overview" && "page"} />
          {STEPS.map(([step, label]) => {
            const { reached, count, ...state } = steps[step];
            return <PaneRow key={step} name={label} to={reached || here === step ? stepHref(step, ref) : null} count={count || null} state={state} current={here === step && "page"} />;
          })}
        </PaneGroup>
      </div>
    </nav>
  );
}
