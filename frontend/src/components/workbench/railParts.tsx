import type { ReactNode } from "react";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { useMe } from "../../lib/reviewer";
import { stateProps, type WorkspaceState } from "../../lib/runningNow";
import { RAIL_OBJECTS, WORKSPACE_ICON, areaOf, workspaceHref, type AreaId, type ObjectArea } from "../../lib/workbench";
import { LineIcon } from "../LineIcon";
import { ReviewerField } from "../ReviewerField";
import { SignedInAs } from "../SignedInAs";

/** What the app gives the main navigation, in both its forms: the rail and the phone's bar. */
export type RailProps = {
  hash: string;
  inbox: number | null;
  /** What waits and runs in a workspace, for the dot on its icon. */
  stateOf?: (id: WorkspaceId) => WorkspaceState;
  onSearch: () => void;
  onAsk?: () => void;
  askShown?: boolean;
  panelShown: boolean;
  onPanel: () => void;
  leftShown?: boolean;
  onToggleLeft?: () => void;
};

function AreaLink({ id, name, href, icon, hash, count = null, className, state }: { id: AreaId; name: string; href: string; icon: ReactNode; hash: string; count?: number | null; className?: string; state?: WorkspaceState }) {
  return (
    <a className={className} href={href} {...(state && stateProps(state))} aria-label={count ? `${name} ${count}` : name} aria-current={areaOf(hash) === id ? "page" : undefined}>
      <span className="wb-icon">{icon}</span>
      <span className="wb-label">{name}</span>
      {count ? <span className="wb-count">{count}</span> : null}
    </a>
  );
}

/** Home, Inbox, Companies, Portfolios or Agent ARP; the Inbox carries how much waits. */
export function ObjectLink({ id, hash, inbox }: { id: ObjectArea; hash: string; inbox: number | null }) {
  const { name, href } = RAIL_OBJECTS.find((o) => o.id === id)!;
  const waits = id === "inbox" ? inbox : null;
  return <AreaLink id={id} name={name} href={href} hash={hash} count={waits} icon={<LineIcon name={name} size={16} lit={!!waits} />} />;
}

/** A workspace, with a dot on its icon for what waits or runs in it. */
export function WorkspaceLink({ id, hash, stateOf, className }: { id: WorkspaceId; hash: string; stateOf?: RailProps["stateOf"]; className?: string }) {
  return <AreaLink id={id} name={WORKSPACES.find((w) => w.id === id)!.name} href={workspaceHref(id)} hash={hash} className={className} icon={<LineIcon name={WORKSPACE_ICON[id]} size={16} />} state={stateOf?.(id)} />;
}

export function AccountPopover() {
  const me = useMe();
  return (
    <div className="wb-account-pop" role="group" aria-label="Account">
      {!me && <ReviewerField hint={false} />}
      <SignedInAs />
    </div>
  );
}
