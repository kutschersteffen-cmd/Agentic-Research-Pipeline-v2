import { useState } from "react";
import { useListSearch } from "../../../lib/useListSearch";
import { dayMonth } from "../../../lib/issuer360";
import { byYear, contactPath, FILTERS, isTalk, kindText, summaryOf, titleOf, type Contact, type Filter } from "./stewardshipPage";

const searched = (c: Contact) => [c.title, c.summary, c.with_whom, c.theme].join(" ");
/** `10 Dec`: the year stands above the rows. */
const day = (c: Contact) => (c.date ? dayMonth(c.date).replace(/ \d{4}$/, "") : null);

function Row({ contact: c, companyRef, color }: { contact: Contact; companyRef: string; color: string }) {
  const summary = summaryOf(c);
  return (
    <li>
      <a href={contactPath(companyRef, c.contact_id)}>
        <i className="st-mark" data-filled={isTalk(c) || undefined} style={{ color }} />
        <span className="muted">{[day(c), c.with_whom ? `${kindText(c)} with ${c.with_whom}` : kindText(c)].filter(Boolean).join(", ")}</span>
        <b>{titleOf(c)}</b>
        {summary && <span>{summary}</span>}
        {c.step_after && <span className="st-reached">{c.step_after}</span>}
      </a>
    </li>
  );
}

type Props = { companyRef: string; contacts: Contact[]; colorOf: (theme: string) => string };

/** Every contact, newest first, in a window of a fixed size; a click opens the contact. */
export function Interactions({ companyRef, contacts, colorOf }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  // Searched before it is filtered, so that the search field stays where it is when the filter leaves few rows.
  const { shown: found, search } = useListSearch(contacts, searched, "Search interactions");
  const shown = found.filter(FILTERS.find(([id]) => id === filter)![2]);
  return (
    <section className="wb-section st-interactions">
      <div className="st-head">
        <h2>Interactions</h2>
        {contacts.length > 0 && (
          <div className="st-filter" role="group" aria-label="Show">
            {FILTERS.map(([id, label]) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{id === "all" ? `${label}, ${contacts.length}` : label}</button>)}
          </div>
        )}
      </div>
      {search}
      {shown.length === 0 ? <p className="muted">{contacts.length ? "No such contact." : "None yet."}</p> : (
        <div className="scroll-box" tabIndex={0} role="region" aria-label="Interactions">
          {byYear(shown).map(([year, rows]) => (
            <div key={year}>
              <h3>{year}</h3>
              <ol className="st-contacts">{rows.map((c) => <Row key={c.contact_id} contact={c} companyRef={companyRef} color={colorOf(c.theme)} />)}</ol>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
