import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { useMe, useReviewer } from "../../lib/reviewer";
import { useTheme } from "../../lib/theme";
import { RAIL_OBJECTS, RAIL_WORKSPACES, WORKSPACE_ICON, areaOf, type AreaId } from "../../lib/workbench";
import { ArpLockup } from "../ArpLockup";
import { LineIcon } from "../LineIcon";
import { OrbMark } from "../OrbMark";
import { ReviewerField } from "../ReviewerField";
import { SignedInAs } from "../SignedInAs";

/** The areas a phone's bar shows itself; its Menu button holds the others. */
const ON_BAR: AreaId[] = ["home", "inbox"];

/** Closes an open popover on Escape, which gives the focus back to its button (the first in `box`), and on a press outside `box`. */
function useAway(open: boolean, box: RefObject<HTMLElement | null>, setOpen: (open: boolean) => void) {
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => e.target instanceof Node && !box.current?.contains(e.target) && setOpen(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      box.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open, box, setOpen]);
}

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
  const [menu, setMenu] = useState(false);
  const popover = useRef<HTMLDivElement>(null);
  const menuBox = useRef<HTMLDivElement>(null);
  useAway(menu, menuBox, setMenu);
  useAway(account, popover, setAccount);
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);

  const link = (id: AreaId, name: string, href: string, icon: ReactNode, count?: number | null) => (
    <div key={id} className="wb-nav-item" data-area={id}>
      <a href={href} aria-label={count ? `${name} ${count}` : name} title={name} aria-current={area === id ? "page" : undefined}>
        <span className="wb-icon">{icon}</span>
        <span className="wb-label">{name}</span>
        {count ? <span className="wb-count">{count}</span> : null}
      </a>
    </div>
  );

  const workspaceLink = (id: WorkspaceId) => link(id, WORKSPACES.find((w) => w.id === id)!.name, `#/${id}`, <LineIcon name={WORKSPACE_ICON[id]} size={16} />);

  return (
    <nav className="wb-rail" aria-label="Main" data-compact={compact ? "true" : undefined}>
      <div className="wb-rail-top">
        <a className="wb-logo" href="#/home" aria-label="ARP home" title="ARP home">
          <ArpLockup size={16} />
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
            <LineIcon name="Collapse" size={16} />
          </button>
        )}
      </div>
      <div className="wb-nav-scroll">
        {RAIL_OBJECTS.map((o) => link(o.id, o.name, o.href, <LineIcon name={o.name} size={16} lit={o.id === "inbox" && !!inbox} />, o.id === "inbox" ? inbox : null))}
        <hr />
        {RAIL_WORKSPACES.map((id) => workspaceLink(id))}
      </div>
      {/* a phone's bar has room for the first objects only: every other area is one tap away, with its name */}
      <div className="wb-menu" ref={menuBox}>
        <button type="button" aria-label="Menu" aria-expanded={menu} data-here={area !== null && !ON_BAR.includes(area)} onClick={() => setMenu(!menu)}>
          <LineIcon name="Menu" size={16} />
        </button>
        {menu && (
          <div className="wb-menu-pop" role="group" aria-label="All areas" onClick={() => setMenu(false)}>
            {RAIL_OBJECTS.filter((o) => !ON_BAR.includes(o.id)).map((o) => link(o.id, o.name, o.href, <LineIcon name={o.name} size={16} />))}
            {RAIL_WORKSPACES.map((id) => workspaceLink(id))}
            <hr />
            <button type="button" onClick={toggleTheme}>
              <span className="wb-icon"><LineIcon name="Theme" size={16} /></span>
              <span className="wb-label">Switch theme</span>
            </button>
          </div>
        )}
      </div>
      <div className="wb-rail-end">
        <button type="button" aria-label="Search" title="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}>
          <span className="wb-icon"><LineIcon name="Search" size={16} /></span>
          <span className="wb-label">Search</span>
        </button>
        <button type="button" className="wb-rail-theme" aria-label="Theme" title="Switch light and dark theme" onClick={toggleTheme}>
          <span className="wb-icon"><LineIcon name="Theme" size={16} /></span>
          <span className="wb-label">Theme</span>
        </button>
        <div className="wb-account" ref={popover}>
          <button type="button" aria-label="Account" title="Account" aria-expanded={account} onClick={() => setAccount(!account)}>
            <span className="wb-icon"><LineIcon name="Account" size={16} /></span>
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
            <span className="wb-icon"><LineIcon name="Workspace pane" size={16} /></span>
            <span className="wb-label">Workspace pane</span>
          </button>
        )}
        {onAsk && (
          <button type="button" className="wb-rail-ask" aria-label="Ask ARP" title="Ask ARP (/)" aria-pressed={askShown} aria-keyshortcuts="/" onClick={onAsk}>
            <span className="wb-icon"><OrbMark size={16} className="arp-mark" /></span>
            <span className="wb-label">Ask ARP</span>
          </button>
        )}
        <button type="button" className="wb-rail-panel" aria-label="Panel" title="Context panel (Ctrl Alt B)" aria-expanded={panelShown} aria-keyshortcuts="Control+Alt+B" onClick={onPanel}>
          <span className="wb-icon"><LineIcon name="Panel" size={16} /></span>
          <span className="wb-label">Panel</span>
        </button>
      </div>
    </nav>
  );
}
