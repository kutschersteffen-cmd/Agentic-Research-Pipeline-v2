import "../../styles/themeLabNav.css";
import { ResearchNav } from "../../features/rd_lab/research/ResearchNav";
import { RisksNav } from "../../features/rd_lab/risks/RisksNav";
import { PaneIcon } from "../../components/Icon";
import { stateProps } from "../../lib/runningNow";
import { useWorkspaceStates } from "../../lib/useInbox";
import { STEPS, overviewHref, stepHref, type Address, type Step } from "./address";
import { refOf, type ThemeState } from "./themeApi";

type Dot = "idle" | "done" | "run" | "warn" | "fail";
const DOT_TEXT: Record<Dot, string> = { idle: "not started", done: "done", run: "running", warn: "waits for a person", fail: "failed" };

const RUN_DOT: Record<string, Dot> = { pending: "run", running: "run", failed: "fail", cancelled: "warn" };

function dots(t: ThemeState | null): Record<Step, Dot> {
  const none: Record<Step, Dot> = { graph: "idle", activities: "idle", schema: "idle", companies: "idle", results: "idle" };
  if (!t) return none;
  const approved = t.status === "approved";
  const run = RUN_DOT[t.run_status ?? ""];
  return {
    graph: t.build.state === "running" ? "run" : t.build.state === "failed" ? "fail" : t.boxes > 0 || approved ? "done" : "idle",
    activities: approved ? "done" : t.boxes > 0 && t.build.state !== "running" ? "warn" : "idle",
    schema: approved ? "done" : "idle",
    companies: !approved || !t.run_id ? "idle" : run ?? (t.ratings.unclear || t.new_filings ? "warn" : "done"),
    results: t.ratings.state === "approved" ? "done" : t.run_id && !run && !t.ratings.unclear ? "warn" : "idle",
  };
}

/** Theme Lab's left pane: Themes & Radar, and the five steps of the theme that is open. Theme Radar and Drivers show it without an address.
 * `onRadar`: the Theme Radar is open; it belongs to Themes & Radar, so that link is marked, but not as the open page. */
export function ThemeLabNav({ address, theme = null, onRadar = false, onPick }: { address?: Address; onRadar?: boolean; theme?: ThemeState | null; onPick?: () => void }) {
  const state = dots(theme);
  const stateOf = useWorkspaceStates();
  return (
    <nav className="wb-list" aria-label="Theme Lab" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick?.()}>
      <div className="wb-list-body tb-nav">
        <h2 className="wb-name">Theme Lab</h2>
        <h3>Workflow</h3>
        <a href="#/rdLab" {...stateProps(stateOf("rdLab", "#/rdLab"))} aria-current={address?.screen === "start" ? "page" : onRadar || undefined}><PaneIcon page="Themes & Radar" />Themes &amp; Radar</a>
        <ResearchNav />
        <RisksNav />
        <h3>Theme Builder</h3>
        <a href={overviewHref(theme && refOf(theme))} aria-current={address?.screen === "overview" ? "page" : undefined}><PaneIcon page="Overview" />Overview</a>
        {STEPS.map(([step, label]) => (
          <a key={step} href={stepHref(step, theme && refOf(theme))} aria-current={address?.screen === step ? "page" : undefined}>
            <span className="tb-dot" data-state={state[step]} aria-hidden="true" />{label}
            <span className="visually-hidden">, {DOT_TEXT[state[step]]}</span>
          </a>
        ))}
      </div>
    </nav>
  );
}
