import { useEffect, useRef, useState, type FocusEvent } from "react";
import { useMe, useReviewer } from "../../lib/reviewer";
import { useTheme } from "../../lib/theme";
import { useAway } from "../../lib/useAway";
import { RAIL_OBJECTS, RAIL_WORKSPACES, areaOf } from "../../lib/workbench";
import { LineIcon } from "../LineIcon";
import { ArpLockup } from "../ArpLockup";
import { PhoneBar } from "./PhoneBar";
import { RunningNow } from "./RunningNow";
import { AccountPopover, InboxBadge, ObjectLink, WorkspaceLink, inboxText, type RailProps } from "./railParts";

/** The main navigation: a narrow rail with the icons of the five workspaces and More for everything else. A name shows when the mouse
 * rests on its icon or the keyboard reaches it; a touch screen, which has no hover, keeps the names under the icons (Steffen 2026-12-29). Agent ARP is the one entry for questions and search: the search stands in its left pane. A phone gets a bar at the bottom instead. */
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
        <ArpLockup size={16} />
      </a>
      {RAIL_WORKSPACES.map((id) => <WorkspaceLink key={id} id={id} hash={props.hash} stateOf={props.stateOf} className="wb-spot" />)}
      <More {...props} />
      <RunningNow running={props.running ?? []} ended={props.ended ?? []} />
    </nav>
  );
}

/** Everything that is not a workspace. The button carries the Inbox count, so what waits shows without opening it. */
function More({ hash, inbox, panelShown, onPanel, leftShown, onToggleLeft }: RailProps) {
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
      <button ref={button} type="button" className="wb-spot" data-icon-name={open ? undefined : "More"} aria-label={inbox ? `More, ${inboxText(inbox)}` : "More"} title={inbox === "?" ? "The Inbox could not be read. ARP tries again by itself." : undefined} aria-expanded={open !== null} aria-current={here || undefined} onClick={() => setOpen(open ? null : "more")}>
        <span className="wb-icon"><LineIcon name="More" size={16} /></span>
        <span className="wb-label">More</span>
        <InboxBadge count={inbox} />
      </button>
      {open === "more" && (
        <div className="wb-menu-pop" role="group" aria-label="More">
          <div onClick={choose(() => {})}>{RAIL_OBJECTS.map((o) => <ObjectLink key={o.id} id={o.id} hash={hash} inbox={inbox} />)}</div>
          <hr />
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
