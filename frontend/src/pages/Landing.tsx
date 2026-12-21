import { useEffect } from "react";
import { ArpLockup } from "../components/ArpLockup";
import { FlatOrb } from "../components/FlatOrb";
import { LineIcon } from "../components/LineIcon";
import { useRuns } from "../lib/hubData";
import { useMe } from "../lib/reviewer";
import { ACTIVE_STATUSES } from "../lib/runs";
import { WORKSPACES } from "../lib/processes";
import { useNeedsYouCount } from "../lib/useInbox";

const ROW: [name: string, href: string][] = [
  ["Argus View", "#/argus"],
  ["Theme Lab", "#/rdLab"],
  ["StewardIQ", "#/stewardiq"],
  ["Design Studio", "#/transitionIntel"],
  ["Data Hub", "#/dataHub"],
];
const purpose = (name: string) => WORKSPACES.find((w) => w.name === name)?.purpose ?? "";

/** ARP's front door (spec linear-a-brand): the promise, one way in, and the flat Orb, which assembles when the page opens. */
export function Landing() {
  const { runs } = useRuns();
  const waiting = useNeedsYouCount();
  const working = !!runs?.some((r) => ACTIVE_STATUSES.has(r.status));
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
              Review what waits{waiting !== null && Number.isInteger(waiting) && waiting > 0 && <> <span>{waiting}</span></>} →
            </a>
          </div>
        </div>
        <div className="landing-stage">
          <FlatOrb working={working} />
        </div>
      </main>
      <nav className="landing-ws" aria-label="Workspaces">
        {ROW.map(([label, href]) => (
          <a key={href} href={href}>
            <LineIcon name={label as "Argus View"} size={28} />
            <b>{label}</b>
            <span>{purpose(label)}</span>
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
