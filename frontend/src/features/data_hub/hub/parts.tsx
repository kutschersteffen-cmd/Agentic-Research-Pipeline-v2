import "../../../styles/widgets.css";
import type { Crumb } from "../../../components/PageBar";
import "../../../styles/portfolios.css";
import "../../../styles/dataRelease.css";
import "../library/library.css"; // `.lib-facts`
import "./hub.css";
import type { ReactNode } from "react";
import { HubPage, NotRead } from "../release/parts";
import { nextOf, type Way } from "./hubText";
import type { Feed, Overview } from "./api";
import { useOverview } from "./useOverview";

/** The Data Hub's state, or why it cannot be shown: every page of the Overview and of Feeds stands on it. */
export function WithOverview({ title, above, children }: { title: string; above?: Crumb[]; children: (overview: Overview) => ReactNode }) {
  const { denied, query } = useOverview();
  return (
    <HubPage title={title} above={above}>
      {denied ? <NoAccess />
        : query.data ? children(query.data)
        : <NotRead read={query} failed="ARP could not read the state of the data. What is in use has not changed." />}
    </HubPage>
  );
}

export const NoAccess = () => <p>Needs holdings access.</p>;

const Ways = ({ ways }: { ways: Way[] }) => (
  <span className="wg-actions">{ways.map((w, i) => <a key={w.label + w.href} className={`button-link ${i ? "secondary" : "btn-primary"}`} href={w.href}>{w.label}</a>)}</span>
);

export const NoRole = () => <p className="muted">You can read the Data Hub. Loading, matching and deciding need the role analyst.</p>;

/** What to do next, in one line with its buttons. */
export function NextStep({ overview, mayPrepare, errors = 0 }: { overview: Overview; mayPrepare: boolean; errors?: number }) {
  const next = nextOf(overview, errors);
  return (
    <div className="dr-status">
      <div><h2>{next.title}</h2><p>{next.text}</p></div>
      {mayPrepare && <Ways ways={next.ways} />}
    </div>
  );
}

const TONE: Partial<Record<Feed["status"], string>> = { behind: "person", failed: "error", waiting: "run" };
export const FeedStatus = ({ feed }: { feed: Feed }) => <span className="dh-status" data-tone={TONE[feed.status]}>{feed.status_text}</span>;
