import { useEffect } from "react";
import { ArpLockup } from "../components/ArpLockup";
import { BlackHole } from "../components/BlackHole";
import { LineIcon } from "../components/LineIcon";
import { useRuns } from "../lib/hubData";
import { useMe } from "../lib/reviewer";
import { ACTIVE_STATUSES } from "../lib/runs";
import { WORKSPACES } from "../lib/processes";
import { RAIL_WORKSPACES, WORKSPACE_ICON, workspaceHref } from "../lib/workbench";
import { useNeedsYouCount } from "../lib/useInbox";

const ROW = RAIL_WORKSPACES.map((id) => WORKSPACES.find((w) => w.id === id)!);

/** ARP's front door (spec linear-a-brand): the promise, one way in, and the black hole, which shows whether an agent works or something waits for a person. */
export function Landing() {
  const { runs } = useRuns();
  const waiting = useNeedsYouCount();
  // Work wins over waiting; until an answer has come, nothing runs and nothing waits.
  const working = !!runs?.some((r) => ACTIVE_STATUSES.has(r.status));
  const holdsReview = waiting !== null && Number.isInteger(waiting) && waiting > 0;
  // The loopback dev sign-in is called "dev"; "Signed in as dev" says nothing.
  const name = useMe()?.name.trim() ?? "";
  // Enter opens ARP unless a link or button has the focus: then it does what that element does.
  useEffect(() => {
    const open = (e: KeyboardEvent) => {
      if (e.key === "Enter" && document.activeElement === document.body) window.location.hash = "#/home";
    };
    document.addEventListener("keydown", open);
    return () => document.removeEventListener("keydown", open);
  }, []);
  return (
    <div className="landing">
      <header className="landing-bar">
        <span className="landing-brand">
          <span className="landing-mark"><ArpLockup size={24} /></span>
          <span className="landing-full">Agentic Research Platform</span>
        </span>
        {name && name !== "dev" && <span className="landing-user">Signed in as {name}</span>}
        <a className="landing-pill-open" href="#/home">Open ARP <kbd aria-hidden="true">↵</kbd></a>
      </header>
      <main className="landing-main">
        <div className="landing-copy">
          <h1>Company research and stewardship at scale.</h1>
          <p>Leveraging expert judgement through Agents.</p>
          <div className="landing-actions">
            <a className="landing-open" href="#/home">Open ARP <kbd aria-hidden="true">↵</kbd></a>
            <a className="landing-needs" href="#/inbox">
              Review what waits{holdsReview && <> <span>{waiting}</span></>} →
            </a>
          </div>
        </div>
        <div className="landing-stage">
          <BlackHole state={working ? "work" : holdsReview ? "wait" : "rest"} />
        </div>
      </main>
      <nav className="landing-ws" aria-label="Workspaces">
        {ROW.map((w) => (
          <a key={w.id} href={workspaceHref(w.id)}>
            <LineIcon name={WORKSPACE_ICON[w.id]} size={28} />
            <b>{w.name}</b>
            <span>{w.purpose}</span>
          </a>
        ))}
      </nav>
      <footer className="landing-foot">
        <span>ARP v2</span>
        <span>Agents draft, people decide.</span>
        <span className="landing-hint"><kbd aria-hidden="true">↵</kbd> open</span>
      </footer>
    </div>
  );
}
