import { useState } from "react";
import { Orb } from "../components/Orb";
import { useRuns } from "../lib/hubData";
import { useNeedsYouCount } from "../lib/useInbox";
import { PROMISES, pillText } from "../lib/landing";
import { ACTIVE_STATUSES } from "../lib/runs";
import { useMe } from "../lib/reviewer";
import { ArpLockup } from "../components/ArpLockup";
import { LineIcon } from "../components/LineIcon";

const WORKSPACES = [
  ["Argus View", "#/argus"],
  ["Theme Lab", "#/rdLab"],
  ["StewardIQ", "#/stewardiq"],
  ["Design Studio", "#/transitionIntel"],
  ["Data Hub", "#/dataHub"],
] as const;

/** ARP's front door: the promise, one way in, and the Orb, which assembles when the page opens. */
export function Landing() {
  // The Orb speaks while "Open ARP" is hovered or focused.
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const { runs } = useRuns();
  const waiting = useNeedsYouCount();
  const running = runs && runs.filter((r) => ACTIVE_STATUSES.has(r.status)).length;
  const pill = pillText(running, waiting);
  // The loopback dev sign-in is called "dev"; "Signed in as dev" says nothing.
  const name = useMe()?.name.trim() ?? "";
  return (
    <div className="landing">
      <header className="landing-bar">
        <span className="landing-brand">
          <span className="landing-mark"><ArpLockup size={24} /></span>
          <span className="landing-full">Agentic Research Platform</span>
        </span>
        {name && name !== "dev" && <span className="landing-user">Signed in as {name}</span>}
      </header>
      <main className="landing-main">
        <div className="landing-copy">
          {pill && (
            <p className="landing-pill">
              <i aria-hidden="true" />
              {pill}
            </p>
          )}
          <h1>Company research and stewardship at scale.</h1>
          <p>Leveraging expert judgement through Agents.</p>
          <div className="landing-actions">
            <a
              className="landing-open"
              href="#/home"
              onPointerEnter={() => setHover(true)}
              onPointerLeave={() => setHover(false)}
              onFocus={() => setFocus(true)}
              onBlur={() => setFocus(false)}
            >
              Open ARP <span>→</span>
            </a>
            <a className="landing-needs" href="#/review">
              Needs you
              {waiting !== null && Number.isInteger(waiting) && waiting > 0 && <> <span>{waiting}</span></>}
            </a>
          </div>
          <div className="landing-ws">
            {WORKSPACES.map(([label, href]) => (
              <a key={href} href={href}>
                <LineIcon name={label} size={16} />
                {label}
              </a>
            ))}
          </div>
        </div>
        <div className="landing-stage">
          <Orb place="landing" intro label speaking={hover || focus} />
        </div>
      </main>
      <footer className="landing-promises">
        {PROMISES.map(([n, title, line]) => (
          <div key={title}>
            <span className="landing-n">{n}</span>
            <b>{title}</b>
            <span className="landing-line">{line}</span>
          </div>
        ))}
      </footer>
    </div>
  );
}
