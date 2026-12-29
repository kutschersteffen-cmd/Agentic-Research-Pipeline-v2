import { useRef, useState } from "react";
import { useTheme } from "../../lib/theme";
import { useAway } from "../../lib/useAway";
import { RAIL_OBJECTS, RAIL_WORKSPACES, areaOf, type AreaId, type ObjectArea } from "../../lib/workbench";
import { LineIcon } from "../LineIcon";
import { RunningNow } from "./RunningNow";
import { AccountPopover, ObjectLink, WorkspaceLink, type RailProps } from "./railParts";

/** The areas the bar shows itself; its Menu button holds the others. */
const ON_BAR: ObjectArea[] = ["home", "inbox", "agent"];
const onBar = (area: AreaId | null) => ON_BAR.some((id) => id === area);

/** The main navigation on a phone: a bar at the bottom. */
export function PhoneBar({ hash, inbox, stateOf, running = [], ended = [], panelShown, onPanel, leftShown, onToggleLeft }: RailProps) {
  const area = areaOf(hash);
  const [, toggleTheme] = useTheme();
  const [account, setAccount] = useState(false);
  const [menu, setMenu] = useState(false);
  const accountBox = useRef<HTMLDivElement>(null);
  const menuBox = useRef<HTMLDivElement>(null);
  useAway(menu, menuBox, setMenu);
  useAway(account, accountBox, setAccount);

  return (
    <nav className="wb-rail" aria-label="Main">
      <div className="wb-bar-areas">{ON_BAR.map((id) => <ObjectLink key={id} id={id} hash={hash} inbox={inbox} />)}</div>
      <RunningNow running={running} ended={ended} />
      <div className="wb-menu" ref={menuBox}>
        <button type="button" aria-label="Menu" aria-expanded={menu} data-here={area !== null && !onBar(area)} onClick={() => setMenu(!menu)}>
          <LineIcon name="Menu" size={16} />
        </button>
        {menu && (
          <div className="wb-menu-pop" role="group" aria-label="All areas" onClick={() => setMenu(false)}>
            {RAIL_OBJECTS.filter((o) => !onBar(o.id)).map((o) => <ObjectLink key={o.id} id={o.id} hash={hash} inbox={inbox} />)}
            {RAIL_WORKSPACES.map((id) => <WorkspaceLink key={id} id={id} hash={hash} stateOf={stateOf} />)}
            <hr />
            <button type="button" aria-pressed={panelShown} onClick={onPanel}>
              <span className="wb-icon"><LineIcon name="Panel" size={16} /></span>Panel
            </button>
            <button type="button" onClick={toggleTheme}>
              <span className="wb-icon"><LineIcon name="Theme" size={16} /></span>Switch theme
            </button>
          </div>
        )}
      </div>
      <div className="wb-rail-end">
        <div ref={accountBox}>
          <button type="button" aria-label="Account" aria-expanded={account} onClick={() => setAccount(!account)}><LineIcon name="Account" size={16} /></button>
          {account && <AccountPopover />}
        </div>
        {onToggleLeft && <button type="button" aria-label="Workspace pane" aria-expanded={leftShown} onClick={onToggleLeft}><LineIcon name="Workspace pane" size={16} /></button>}
      </div>
    </nav>
  );
}
