import type { ReactNode } from "react";
import { WORKSPACES, type WorkspaceId } from "../../lib/processes";
import { useMe } from "../../lib/reviewer";
import { stateProps, type WorkspaceState } from "../../lib/runningNow";
import { RAIL_OBJECTS, WORKSPACE_ICON, areaOf, workspaceHref, type AreaId, type ObjectArea } from "../../lib/workbench";
import type { RunManifest } from "../../types";
import { LineIcon } from "../LineIcon";
import { ReviewerField } from "../ReviewerField";
import { SignedInAs } from "../SignedInAs";

export type InboxCount = number | "?" | null;

/** The Inbox's badge, in amber, for what waits. A count nobody received has no badge but a neutral mark, so that it does not look like an empty Inbox. */
export const InboxBadge = ({ count }: { count: InboxCount }) => (count ? <span className={count === "?" ? "wb-unknown" : "wb-count"}>{count}</span> : null);

/** `4 in the Inbox`, for a screen reader and the tooltip. */
export const inboxText = (count: InboxCount) => (count === "?" ? "the Inbox could not be read" : `${count} in the Inbox`);

/** What the app gives the main navigation, in both its forms: the rail and the phone's bar. */
export type RailProps = {
  hash: string;
  /** How much waits; "?" when the Inbox could not be read, null when nothing waits. */
  inbox: InboxCount;
  /** What waits and runs in a workspace, for the dot on its icon. */
  stateOf?: (id: WorkspaceId) => WorkspaceState;
  /** The runs that go now and the ones that ended while the app was open. */
  running?: RunManifest[];
  ended?: RunManifest[];
  panelShown: boolean;
  onPanel: () => void;
  leftShown?: boolean;
  onToggleLeft?: () => void;
};

function AreaLink({ id, name, href, icon, hash, count = null, className, state }: { id: AreaId; name: string; href: string; icon: ReactNode; hash: string; count?: InboxCount; className?: string; state?: WorkspaceState }) {
  return (
    <a className={className} data-icon-name={className ? name : undefined} href={href} {...(state && stateProps(state))} aria-label={count === "?" ? `${name}, could not be read` : count ? `${name} ${count}` : name} aria-current={areaOf(hash) === id ? "page" : undefined}>
      <span className="wb-icon">{icon}</span>
      <span className="wb-label">{name}</span>
      <InboxBadge count={count} />
    </a>
  );
}

/** Home, Inbox, Companies, Portfolios or Agent ARP; the Inbox carries how much waits. */
export function ObjectLink({ id, hash, inbox }: { id: ObjectArea; hash: string; inbox: InboxCount }) {
  const { name, href } = RAIL_OBJECTS.find((o) => o.id === id)!;
  const waits = id === "inbox" ? inbox : null;
  return <AreaLink id={id} name={name} href={href} hash={hash} count={waits} icon={<LineIcon name={name} size={16} lit={!!waits && waits !== "?"} />} />;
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
