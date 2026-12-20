import { useEffect, useRef, useState, type ReactNode } from "react";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { useMe, useReviewer } from "../../lib/reviewer";
import { useTheme } from "../../lib/theme";
import { RAIL_OBJECTS, RAIL_WORKSPACES, areaOf, type AreaId } from "../../lib/workbench";
import { WORKSPACE_ICONS } from "../../lib/workspaceIcons";
import { ReviewerField } from "../ReviewerField";
import { SignedInAs } from "../SignedInAs";

// The pixel "ARP" lockup, as the landing page draws it.
const LOCKUP =
  "M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z";

const WS_ICON_KEY: Record<WorkspaceId, keyof typeof WORKSPACE_ICONS> = {
  argus: "argus",
  rdLab: "rdlab",
  stewardiq: "stewardiq",
  transitionIntel: "transition",
  dataHub: "datahub",
};

function LineIcon({ d }: { d: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function WorkspaceIcon({ id }: { id: WorkspaceId }) {
  const icon = WORKSPACE_ICONS[WS_ICON_KEY[id]];
  return (
    <svg className="wb-ws-icon" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={icon.outline} />
      <path className="wb-ws-hot" d={icon.hot} />
    </svg>
  );
}

const SEARCH = "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM10.5 10.5 14 14";
const ASK_ICON = "M8 2.5a5.5 5.5 0 0 0-4.7 8.4L2.5 13.5l2.7-.8A5.5 5.5 0 1 0 8 2.5z";
const THEME = "M8 2.5a5.5 5.5 0 1 0 0 11zM8 2.5v11";
const ACCOUNT = "M8 2.5a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM2.5 13.5c.6-2.6 2.7-4 5.5-4s4.9 1.4 5.5 4";
const PANEL = "M2.5 2.5h11v11h-11zM10 2.5v11";
const LEFT_PANE = "M2.5 2.5h11v11h-11zM6 2.5v11";
const COLLAPSE = "M2.5 2.5h11v11h-11zM6 2.5v11";

/** Top-level navigation rail: ARP logo, research objects, and workspaces (labels always visible by default;
 * workspace screens live in the dedicated Left Panel). Collapses to a 56 px icon rail on demand. */
export function Rail({
  hash,
  inbox,
  onSearch,
  onAsk,
  askShown = false,
  panelShown,
  onPanel,
  leftShown,
  onToggleLeft,
  compact = false,
  onToggleCompact,
}: {
  hash: string;
  search?: string;
  inbox: number | null;
  onSearch: () => void;
  onAsk?: () => void;
  askShown?: boolean;
  panelShown: boolean;
  onPanel: () => void;
  leftShown?: boolean;
  onToggleLeft?: () => void;
  compact?: boolean;
  onToggleCompact?: () => void;
}) {
  const area = areaOf(hash);
  const me = useMe();
  const [reviewer, setReviewer] = useReviewer();
  const [, toggleTheme] = useTheme();
  const [account, setAccount] = useState(false);
  const popover = useRef<HTMLDivElement>(null);
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);
  useEffect(() => {
    if (!account) return;
    const away = (e: Event) => e.target instanceof Node && !popover.current?.contains(e.target) && setAccount(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setAccount(false);
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [account]);

  const link = (id: AreaId, name: string, href: string, icon: ReactNode, count?: number | null) => (
    <div key={id} className="wb-nav-item">
      <a href={href} aria-label={count ? `${name} ${count}` : name} title={name} aria-current={area === id ? "page" : undefined}>
        <span className="wb-icon">{icon}</span>
        <span className="wb-label">{name}</span>
        {count ? <span className="wb-count">{count}</span> : null}
      </a>
    </div>
  );

  return (
    <nav className="wb-rail" aria-label="Main" data-compact={compact ? "true" : undefined}>
      <div className="wb-rail-top">
        <a className="wb-logo" href="#/home" aria-label="ARP home" title="ARP home">
          <svg viewBox="0 0 206 62" width="40" height="12" aria-hidden="true">
            <path fill="currentColor" d={LOCKUP} />
            <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
          </svg>
        </a>
        {onToggleCompact && (
          <button
            type="button"
            className="wb-collapse"
            aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
            title={compact ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!compact}
            onClick={onToggleCompact}
          >
            <LineIcon d={COLLAPSE} />
          </button>
        )}
      </div>
      <div className="wb-nav-scroll">
        {RAIL_OBJECTS.map((o) => link(o.id, o.name, o.href, <LineIcon d={o.icon} />, o.id === "inbox" ? inbox : null))}
        <hr />
        {RAIL_WORKSPACES.map((id) => {
          const w = WORKSPACES.find((x) => x.id === id)!;
          return link(id, w.name, `#/${id}`, <WorkspaceIcon id={id} />);
        })}
      </div>
      <div className="wb-rail-end">
        <button type="button" aria-label="Search" title="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}>
          <span className="wb-icon"><LineIcon d={SEARCH} /></span>
          <span className="wb-label">Search</span>
        </button>
        <button type="button" aria-label="Theme" title="Switch light and dark theme" onClick={toggleTheme}>
          <span className="wb-icon"><LineIcon d={THEME} /></span>
          <span className="wb-label">Theme</span>
        </button>
        <div className="wb-account" ref={popover}>
          <button type="button" aria-label="Account" title="Account" aria-expanded={account} onClick={() => setAccount(!account)}>
            <span className="wb-icon"><LineIcon d={ACCOUNT} /></span>
            <span className="wb-label">Account</span>
          </button>
          {account && (
            <div className="wb-account-pop" role="group" aria-label="Account">
              {!me && <ReviewerField hint={false} />}
              <SignedInAs />
            </div>
          )}
        </div>
        {onToggleLeft && (
          <button type="button" className="wb-rail-left" aria-label="Workspace pane" title="Toggle workspace pane" aria-expanded={leftShown} onClick={onToggleLeft}>
            <span className="wb-icon"><LineIcon d={LEFT_PANE} /></span>
            <span className="wb-label">Workspace pane</span>
          </button>
        )}
        {onAsk && (
          <button type="button" className="wb-rail-ask" aria-label="Ask ARP" title="Ask ARP (/)" aria-pressed={askShown} aria-keyshortcuts="/" onClick={onAsk}>
            <span className="wb-icon"><LineIcon d={ASK_ICON} /></span>
            <span className="wb-label">Ask ARP</span>
          </button>
        )}
        <button type="button" className="wb-rail-panel" aria-label="Panel" title="Context panel (Ctrl Alt B)" aria-expanded={panelShown} aria-keyshortcuts="Control+Alt+B" onClick={onPanel}>
          <span className="wb-icon"><LineIcon d={PANEL} /></span>
          <span className="wb-label">Panel</span>
        </button>
      </div>
    </nav>
  );
}
