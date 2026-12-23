import { useState, type ReactNode } from "react";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useDebounced } from "../../../lib/useDebounced";
import { contactPath } from "../../data_hub/companies/stewardshipPage";
import { useDeskSearch } from "./todayApi";

const DELAY_MS = 250;
const stewardship = (company: string) => `#/companies/${encodeURIComponent(company)}/stewardship`;

function Group({ name, children }: { name: string; children: ReactNode[] }) {
  return children.length > 0 && <section><h3>{name}</h3><ul>{children}</ul></section>;
}

/** The search in the bar of Today, Companies and Engagements: companies, people, and everything written down about a contact. */
export function DeskSearch() {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), DELAY_MS);
  const hits = useDeskSearch(q);
  const open = typed.trim().length > 1 && q.length > 1;
  const found = hits.data;
  const none = found && !found.companies.length && !found.people.length && !found.contacts.length;
  return (
    <div className="dk-search" onKeyDown={(e) => { if (e.key === "Escape") setTyped(""); }}>
      <input type="search" aria-label="Search the desk" placeholder="Companies, people, contacts" value={typed} onChange={(e) => setTyped(e.target.value)} />
      {open && (
        <div className="dk-hits" role="region" aria-label="Found">
          {hits.isError && <p className="error-text" role="alert">{detailOf(hits.error)}</p>}
          {hits.isPending && <p className="muted" role="status">Searching…</p>}
          {none && <p className="muted" role="status">Nothing found.</p>}
          {found && (
            <>
              <Group name="Companies">{found.companies.map((c) => <li key={c.company_uuid}><a href={stewardship(c.company_uuid)}>{c.name}</a></li>)}</Group>
              <Group name="People">{found.people.map((p) => <li key={p.name + p.company_uuid}><a href={stewardship(p.company_uuid)}>{p.name}<small>{p.company}</small></a></li>)}</Group>
              <Group name="Contacts">{found.contacts.map((c) => <li key={c.contact_id}><a href={contactPath(c.company_uuid, c.contact_id)}>{c.title}<small>{[c.company, c.date && dayMonth(c.date)].filter(Boolean).join(", ")}</small></a></li>)}</Group>
            </>
          )}
        </div>
      )}
    </div>
  );
}
