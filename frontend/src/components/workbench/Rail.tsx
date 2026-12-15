import { useEffect, useRef, useState, type ReactNode } from "react";
import { WORKSPACES } from "../../lib/processes";
import { useMe, useReviewer } from "../../lib/reviewer";
import { useTheme } from "../../lib/theme";
import { RAIL_OBJECTS, RAIL_WORKSPACES, areaOf } from "../../lib/workbench";
import { ReviewerField } from "../ReviewerField";
import { SignedInAs } from "../SignedInAs";
import { WorkspaceDrawing } from "../WorkspaceDrawing";

// The pixel "ARP" lockup, as the landing page draws it.
const LOCKUP =
  "M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z";

function LineIcon({ d }: { d: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

const SEARCH = "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM10.5 10.5 14 14";
const THEME = "M8 2.5a5.5 5.5 0 1 0 0 11zM8 2.5v11";
const ACCOUNT = "M8 2.5a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM2.5 13.5c.6-2.6 2.7-4 5.5-4s4.9 1.4 5.5 4";
const PANEL = "M2.5 2.5h11v11h-11zM10 2.5v11";

/** The workbench's rail (spec research-workbench, slice 1): the ARP logo, the research objects, a line, the five workspaces, then
 * Search, Theme, Account and Panel. `inbox` is the amber count on Inbox (null: none). */
export function Rail({ hash, inbox, onSearch, panelShown, onPanel }: { hash: string; inbox: number | null; onSearch: () => void; panelShown: boolean; onPanel: () => void }) {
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

  const link = (id: string, name: string, href: string, icon: ReactNode, count?: number | null) => (
    <a key={id} href={href} aria-label={name} title={name} aria-current={area === id ? "page" : undefined}>
      {icon}<span className="rail-name">{name}</span>
      {count ? <span className="wb-count">{count}</span> : null}
    </a>
  );

  return (
    <nav className="wb-rail" aria-label="Main">
      <a className="wb-logo" href="#/home" aria-label="ARP home" title="ARP home">
        <svg viewBox="0 0 206 62" width="40" height="12" aria-hidden="true">
          <path fill="currentColor" d={LOCKUP} />
          <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
        </svg>
      </a>
      {RAIL_OBJECTS.map((o) => link(o.id, o.name, o.href, <LineIcon d={o.icon} />, o.id === "inbox" ? inbox : null))}
      <hr />
      {RAIL_WORKSPACES.map((id) => {
        const w = WORKSPACES.find((x) => x.id === id)!;
        return link(id, w.name, `#/${id}`, <span className="wb-drawing"><WorkspaceDrawing id={id} accent={null} fit /></span>);
      })}
      <div className="wb-rail-end">
        <button type="button" aria-label="Search" title="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}><LineIcon d={SEARCH} /><span className="rail-name">Find tools</span></button>
        <button type="button" aria-label="Theme" title="Switch light and dark theme" onClick={toggleTheme}><LineIcon d={THEME} /></button>
        <div className="wb-account" ref={popover}>
          <button type="button" aria-label="Account" title="Account" aria-expanded={account} onClick={() => setAccount(!account)}><LineIcon d={ACCOUNT} /></button>
          {account && (
            <div className="wb-account-pop" role="group" aria-label="Account">
              {!me && <ReviewerField hint={false} />}
              <SignedInAs />
            </div>
          )}
        </div>
        <button type="button" className="wb-rail-panel" aria-label="Panel" title="Context panel (Ctrl Alt B)" aria-expanded={panelShown} aria-keyshortcuts="Control+Alt+B" onClick={onPanel}><LineIcon d={PANEL} /></button>
      </div>
    </nav>
  );
}
