import type { ReactNode } from "react";
import { stateProps, type WorkspaceState } from "../../lib/runningNow";
import { PageIcon, PaneIcon } from "../Icon";

/** A group of pages in a workspace pane: its title, with a link that starts a new one of its kind, over the pages. */
export function PaneGroup({ title, add, sub = false, children }: { title: string; add?: { href: string; label: string; current?: boolean }; sub?: boolean; children: ReactNode }) {
  return (
    <div className="wb-group" role="group" aria-label={title}>
      <div className="wb-group-head">
        <h3>{title}</h3>
        {add && <a href={add.href} aria-label={add.label} aria-current={add.current ? "page" : undefined}>New</a>}
      </div>
      <ul className={sub ? "branch" : undefined}>{children}</ul>
    </div>
  );
}

/** A name shorter than this fits beside a count of four digits. */
const CUT_FROM = 18;

interface RowProps {
  name: string;
  /** Null while the work has not reached the page: it is shown without a link. */
  to: string | null;
  current?: "page" | "true" | false;
  /** What waits for a person there. The row then has no tooltip, which counts tasks; a screen reader is told what the number is. */
  count?: number | null;
  state?: WorkspaceState;
  /** On the level under a group (`PaneGroup sub`) a row is a word without an icon. People name these: a name that is cut has a tooltip. */
  icon?: boolean;
}

/** One page in a workspace pane, the same in every workspace: icon with the status dot, name, count at the right end. */
export function PaneRow({ name, to, current, count, state, icon = true }: RowProps) {
  if (!to) return <li><span className="wb-row-off" title="Opens once the work gets here">{icon && <span className="wb-page-icon"><PageIcon page={name} /></span>}{name}</span></li>;
  return (
    <li>
      <a href={to} {...(state && stateProps(state))} {...(count != null && { title: undefined })} aria-description={count ? "Waiting for you" : undefined} aria-current={current || undefined}>
        {icon && <PaneIcon page={name} />}<span className="wb-row-name" title={icon || name.length < CUT_FROM ? undefined : name}>{name}</span>
        {count ? <>{" "}<span className="wb-waits">{count.toLocaleString("en-US")}</span></> : null}
      </a>
    </li>
  );
}
