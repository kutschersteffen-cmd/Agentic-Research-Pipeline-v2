import { useEffect, useRef, useState, type FocusEvent } from "react";
import { useMe, useReviewer } from "../../lib/reviewer";
import { useTheme } from "../../lib/theme";
import { useAway } from "../../lib/useAway";
import { RAIL_OBJECTS, RAIL_WORKSPACES, areaOf } from "../../lib/workbench";
import { LineIcon } from "../LineIcon";
import { OrbMark } from "../OrbMark";
import { PhoneBar } from "./PhoneBar";
import { AccountPopover, ObjectLink, WorkspaceLink, type RailProps } from "./railParts";

/** The main navigation: a narrow rail with the five workspaces, each with its name under its icon, and More for everything else
 * (Steffen 2026-12-27). A phone gets a bar at the bottom instead. */
export function Rail({ phone = false, ...props }: RailProps & { phone?: boolean }) {
  const me = useMe();
  const [reviewer, setReviewer] = useReviewer();
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);

  if (phone) return <PhoneBar {...props} />;
  return (
    <nav className="wb-rail" aria-label="Main">
      <a className="wb-logo" href="#/home" aria-label="ARP home" title="ARP home">
        <OrbMark size={16} className="arp-mark" />
      </a>
      {RAIL_WORKSPACES.map((id) => <WorkspaceLink key={id} id={id} hash={props.hash} stateOf={props.stateOf} className="wb-spot" />)}
      <More {...props} />
    </nav>
  );
}

/** Everything that is not a workspace. The button carries the Inbox count, so what waits shows without opening it. */
function More({ hash, inbox, onSearch, onAsk, askShown, panelShown, onPanel, leftShown, onToggleLeft }: RailProps) {
  const [, toggleTheme] = useTheme();
  const [open, setOpen] = useState<"more" | "account" | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useAway(open !== null, box, () => setOpen(null));
  const here = RAIL_OBJECTS.some((o) => o.id === areaOf(hash));
  /** A choice closes the list. The focus goes to the button first, so that a window that opens can give it back. */
  const choose = (action: () => void) => () => {
    button.current?.focus();
    setOpen(null);
    action();
  };

  /** The list lies over the workspace pane, so it closes when the focus moves on to something behind it. */
  const onBlur = (e: FocusEvent) => {
    if (e.relatedTarget && !box.current?.contains(e.relatedTarget)) setOpen(null);
  };
  const openAccount = () => {
    button.current?.focus();
    setOpen("account");
  };

  return (
    <div className="wb-rail-more" ref={box} onBlur={onBlur}>
      <button ref={button} type="button" className="wb-spot" aria-label={inbox ? `More, ${inbox} in the Inbox` : "More"} aria-expanded={open !== null} aria-current={here || undefined} onClick={() => setOpen(open ? null : "more")}>
        <span className="wb-icon"><LineIcon name="More" size={16} /></span>
        <span className="wb-label">More</span>
        {inbox ? <span className="wb-count">{inbox}</span> : null}
      </button>
      {open === "more" && (
        <div className="wb-menu-pop" role="group" aria-label="More">
          <div onClick={choose(() => {})}>{RAIL_OBJECTS.map((o) => <ObjectLink key={o.id} id={o.id} hash={hash} inbox={inbox} />)}</div>
          <hr />
          <button type="button" title="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={choose(onSearch)}>
            <span className="wb-icon"><LineIcon name="Search" size={16} /></span>Search
          </button>
          {onAsk && (
            <button type="button" title="Ask ARP (/)" aria-pressed={askShown} aria-keyshortcuts="/" onClick={choose(onAsk)}>
              <span className="wb-icon"><OrbMark size={16} className="arp-mark" /></span>Ask ARP
            </button>
          )}
          <button type="button" title="Switch light and dark theme" onClick={choose(toggleTheme)}>
            <span className="wb-icon"><LineIcon name="Theme" size={16} /></span>Theme
          </button>
          <button type="button" onClick={openAccount}>
            <span className="wb-icon"><LineIcon name="Account" size={16} /></span>Account
          </button>
          {onToggleLeft && (
            <button type="button" title="Toggle workspace pane" aria-pressed={leftShown} onClick={choose(onToggleLeft)}>
              <span className="wb-icon"><LineIcon name="Workspace pane" size={16} /></span>Workspace pane
            </button>
          )}
          <button type="button" title="Context panel (Ctrl Alt B)" aria-pressed={panelShown} aria-keyshortcuts="Control+Alt+B" onClick={choose(onPanel)}>
            <span className="wb-icon"><LineIcon name="Panel" size={16} /></span>Panel
          </button>
        </div>
      )}
      {open === "account" && <AccountPopover />}
    </div>
  );
}
