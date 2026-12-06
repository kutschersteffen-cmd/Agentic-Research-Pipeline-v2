import { useEffect, useId } from "react";
import type { WaitingCounts } from "../types";
import { waitingBadge, workspaceMenuItems } from "../lib/workspaceCard";
import { workspaceOfRoute } from "../lib/processes";
import { useMe, useReviewer } from "../lib/reviewer";
import { useDisclosure } from "../lib/useDisclosure";
import { useTheme } from "../lib/theme";
import { useHouseFlow } from "../pages/ProcessHub";
import { useRuns } from "../lib/hubData";
import { ReviewerField } from "./ReviewerField";
import { SignedInAs } from "./SignedInAs";

const mac = /Mac|iPhone|iPad/.test(navigator.userAgent);

// The pixel "ARP" lockup, placed exactly where the landing header puts it (28px high, 32px in, 24px down).
const LOCKUP =
  "M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z";

type Props = {
  active: string;
  canAsk: boolean;
  waiting: WaitingCounts | null;
  onSearch: () => void;
};

/** The workspaces with their state. Mounted only while the menu is open, so its polling stops when it closes. */
function WorkspaceLinks({ current }: { current: string }) {
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  return workspaceMenuItems(runs, flow, new Date()).map((i) => (
    <a key={i.href} href={i.href} aria-current={i.href === current ? "page" : undefined}>
      <span className="start-topbar-place">
        {i.label}
        <span className="start-topbar-purpose">{i.purpose}</span>
      </span>
      {i.tone && (
        <span className="start-topbar-tag">
          <span className={`hub-mark hub-mark-${i.tone}`} aria-hidden="true" />
          <span className={`hub-status-${i.tone}`}>{i.word}</span>
        </span>
      )}
    </a>
  ));
}

/** The sun (shown in dark, offers light) or the moon (shown in light, offers dark). */
function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const toLight = theme === "dark";
  return (
    <button type="button" className="start-topbar-theme" aria-label={toLight ? "Switch to light theme" : "Switch to dark theme"} onClick={toggle}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" aria-hidden="true">
        {toLight ? (
          <>
            <circle cx="8" cy="8" r="3" />
            <path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1" />
          </>
        ) : (
          <path d="M13.5 9.6A5.7 5.7 0 0 1 6.4 2.5a5.7 5.7 0 1 0 7.1 7.1Z" />
        )}
      </svg>
    </button>
  );
}

/** The top bar on every page but the landing page. Everything the old sidebar said about the person (reviewer
 * name, sign-in) is in the user menu; the workspaces are in the Workspaces menu. */
export function AppTopbar({ active, canAsk, waiting, onSearch }: Props) {
  const me = useMe();
  const name = me?.name ?? "Account";
  const [reviewer, setReviewer] = useReviewer();
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);
  const badge = waiting && waitingBadge(waiting);
  const user = useDisclosure();
  const spaces = useDisclosure();
  const userPopId = useId();
  const spacesPopId = useId();
  const currentSpace = active === "home" ? "#/home" : `#/${workspaceOfRoute(window.location.hash) ?? ""}`;

  return (
    <header className="start-topbar">
      <a className="start-topbar-brand" href="#/home" aria-label="ARP start">
        <svg className="start-topbar-lockup" viewBox="0 0 206 62" aria-hidden="true" focusable="false">
          <path fill="currentColor" d={LOCKUP} />
          <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
        </svg>
      </a>
      <button type="button" className="start-topbar-search" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}>
        <svg className="start-topbar-search-icon" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.6} aria-hidden="true">
          <circle cx="7" cy="7" r="4.5" />
          <path d="M10.5 10.5 14 14" strokeLinecap="round" />
        </svg>
        <span className="start-topbar-search-label">{canAsk ? "Search or ask…" : "Search…"}</span>
        <kbd aria-hidden="true">{mac ? "⌘K" : "Ctrl K"}</kbd>
      </button>
      <div className="start-topbar-end">
        <nav className="start-topbar-nav" aria-label="Main">
          <div ref={spaces.wrapRef} className="start-topbar-spaces">
            <button
              ref={spaces.buttonRef}
              type="button"
              className="start-topbar-spaces-btn"
              aria-expanded={spaces.open}
              aria-controls={spacesPopId}
              onClick={() => spaces.setOpen(!spaces.open)}
            >
              Workspaces
              <svg width="10" height="10" viewBox="0 0 10 10" fill="currentColor" aria-hidden="true">
                <path d="M1 3h8L5 7.5z" />
              </svg>
            </button>
            <div ref={spaces.popRef} id={spacesPopId} className="start-topbar-pop start-topbar-spaces-pop" hidden={!spaces.open}>
              {spaces.open && <WorkspaceLinks current={currentSpace} />}
            </div>
          </div>
          <a href="#/review" aria-current={active === "review" ? "page" : undefined}>
            Needs you
            {badge && (
              <span className="nav-count" title={badge.title} aria-label={badge.title}>
                {badge.text}
              </span>
            )}
          </a>
          <a href="#/reporting" aria-current={active === "reporting" ? "page" : undefined}>
            Reports
          </a>
          <div ref={user.wrapRef} className="start-topbar-user">
            <button
              ref={user.buttonRef}
              type="button"
              className="start-topbar-me"
              aria-label={name}
              aria-expanded={user.open}
              aria-controls={userPopId}
              onClick={() => user.setOpen(!user.open)}
            >
              <span className="start-topbar-avatar" aria-hidden="true">
                {name.slice(0, 1).toUpperCase()}
              </span>
            </button>
            <div ref={user.popRef} id={userPopId} className="start-topbar-pop" hidden={!user.open}>
              {!me && <ReviewerField hint={false} />}
              <SignedInAs />
            </div>
          </div>
          <ThemeToggle />
        </nav>
      </div>
    </header>
  );
}
