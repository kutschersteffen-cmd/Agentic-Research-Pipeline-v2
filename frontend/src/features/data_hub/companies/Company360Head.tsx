import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { dayMonth } from "../../../lib/issuer360";
import { ruleName, withFactNames } from "../../stewardiq/proxybeacon/reviews";
import { emissionsText, EXPECTED_WORDS, inDays, itemsInOrder, missingTopics, overdueCount, plural, stillRecommends, type Data360, type ExpectedItem, type NextMeeting } from "./company360";
import { meetingTypeName } from "./companyStewardship";
import { weightText } from "./ledgerFormat";
import type { useHolders } from "./companyQueries";
import { byNewestContact, type Page } from "./stewardshipPage";
import { GAP } from "../../../lib/gap";

type Holders = ReturnType<typeof useHolders>;
type Topics = Page["engagements"];

/** Portfolio weight, financed emissions, lead steward and contacts; the first two only for those who may read holdings. */
export function Facts({ page, holders, holding }: { page: Page; holders: Holders; holding: Data360["holding"] }) {
  const lead = byNewestContact(page).find((e) => e.open)?.lead;
  const first = page.contacts.map((c) => c.date?.slice(0, 4)).filter((y): y is string => !!y).sort()[0];
  const weight = holders.holders[0]?.weight_pct;
  return (
    <KeyFigures figures={[
      ...(holders.readable ? [{ label: "Portfolio weight", value: holders.holders.length ? weightText(weight) : "Not held", note: holders.holders.length ? plural(holders.holders.length, "portfolio") : undefined }] : []),
      ...(holding ? [{ label: "Financed emissions", value: holding.financed_t != null ? emissionsText(holding.financed_t) : "No value", note: holding.financed_share_pct != null ? `${holding.financed_share_pct.toFixed(1)} % of total` : undefined }] : []),
      { label: "Lead steward", value: lead ?? "None" },
      { label: "Contacts", value: page.contacts.length ? String(page.contacts.length) : "None yet", note: first ? `since ${first}` : undefined },
    ]} />
  );
}

const goalOf = (e: Topics[number]): string => e.objectives.map((o) => o.description).filter(Boolean).join("; ") || e.theme;

type Tracker = Data360["tracker"];

/** The first line of the tab when the Engagement Tracker lacks meetings of the company. */
export function MissingInTracker({ tracker }: { tracker: Tracker }) {
  const [newest] = tracker.missing;
  if (!newest) return null;
  const n = tracker.missing.length;
  return (
    <p className="c3-tracker">
      <b className="st-late">{n === 1 ? "1 meeting is" : `${n} meetings are`} not in the Engagement Tracker</b>
      <span className="muted">{GAP}{dayMonth(newest.date)}{GAP}{newest.title}</span>{GAP}<a href="#/stewardiq/tracker">Log now</a>
    </p>
  );
}

const timeText = (iso: string): string => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The coming engagement: the earliest meeting of the tracker when it is on or before the first stored plan, else that plan. */
function comingOf(planned: Data360["planned"], upcoming: Tracker["upcoming"]) {
  const plan = planned[0];
  if (upcoming && (!plan || upcoming.date <= plan.date)) {
    return { date: upcoming.date, text: upcoming.title, with_whom: upcoming.people.join(", ") || null, time: timeText(upcoming.time), link: upcoming.web_link };
  }
  return plan && { date: plan.date, text: plan.text, with_whom: plan.with_whom, time: null, link: null };
}

export function PlannedEngagement({ page, topics, planned, tracker }: { page: Page; topics: Topics; planned: Data360["planned"]; tracker: Tracker }) {
  const next = comingOf(planned, tracker.upcoming);
  const listed = missingTopics(page);
  const overdue = new Set(topics.filter((e) => overdueCount(e) > 0).map(goalOf));
  const agenda = topics.map(goalOf);
  return (
    <section className="c3-block" aria-labelledby="c3-planned">
      <h2 id="c3-planned">Planned engagement</h2>
      {next ? <p className="c3-when"><b>{dayMonth(next.date)}</b>{next.time && <span>{next.time}</span>}<span>{inDays(next.date)}</span></p> : <p className="muted">No engagement planned.</p>}
      {next && <p>{next.text}{next.with_whom && <span className="muted">{GAP}With {next.with_whom}</span>}{next.link && <>{GAP}<a href={next.link} target="_blank" rel="noreferrer">Open in Outlook</a></>}</p>}
      {agenda.length > 0 && (
        <>
          <h3>Agenda from open topics</h3>
          <ul className="c3-plain">{agenda.map((goal) => <li key={goal}>{goal}{overdue.has(goal) && <b className="st-late"> Overdue</b>}</li>)}</ul>
        </>
      )}
      {topics.length === 0 && listed.length > 0 && <p className="muted">On the engagement list for {listed.map((p) => p.label).join(", ")}, not engaged yet.</p>}
    </section>
  );
}

function Item({ item }: { item: ExpectedItem }) {
  const still = stillRecommends(item);
  const reason = item.reason && (item.rule && item.because !== "escalation" ? withFactNames(item.reason) : item.reason); // only a rule's reason is renamed; a person's own words stay as written
  return (
    <li>
      <p><b>Item {item.item_number ?? "—"}</b>{GAP}{item.description ?? "No description"}</p>
      <p className="c3-expected">
        <b data-against={item.expected === "against" || item.expected === "withhold" || undefined}>{item.expected ? EXPECTED_WORDS[item.expected] : "Not evaluated yet"}</b>
        {reason && <span>{GAP}{reason}</span>}{item.rule && <span className="muted">{GAP}Rule {ruleName(item.rule)}</span>}
      </p>
      {still && <p className="muted">Proxy Desk still recommends {still}.</p>}
    </li>
  );
}

export function NextShareholderMeeting({ meeting }: { meeting: NextMeeting | null }) {
  const items = meeting ? itemsInOrder(meeting.items) : [];
  return (
    <section className="c3-block" aria-labelledby="c3-next">
      <h2 id="c3-next">Next shareholder meeting</h2>
      {!meeting ? <p className="muted">No shareholder meeting on file.</p> : (
        <>
          <p className="c3-when"><b>{dayMonth(meeting.date)}</b><span>{inDays(meeting.date)}</span></p>
          <p>{meetingTypeName(meeting.meeting_type)}{meeting.cutoff && <span className="muted">{GAP}Ballot cutoff {dayMonth(meeting.cutoff)}</span>}{GAP}<a href={`#/proxybeacon?meeting=${encodeURIComponent(meeting.meeting_id)}`}>Open in Proxy Desk</a></p>
          <h3>How we are likely to vote</h3>
          {items.length === 0 ? <p className="muted">No items stored.</p> : (
            <div {...(items.length > 5 ? { className: "scroll-box c3-items", tabIndex: 0, role: "region", "aria-label": "Items of the next meeting" } : {})}>
              <ul className="c3-plain">{items.map((i) => <Item key={i.item_id} item={i} />)}</ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
