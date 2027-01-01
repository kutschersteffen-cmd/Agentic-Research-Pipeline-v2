import { useId, useState, type KeyboardEvent } from "react";
import { CompanyLogo } from "../../../components/ui/CompanyLogo";
import { averageOf, sectorOf, searchCompanies, shareOf, type Company } from "./company";
import { FILED, totals, type Selected, type Votes } from "./cube";
import { percent, type NameOf } from "./names";
import { GAP } from "../../../lib/gap";

/** The search that stays at the top of the company page. It names the company shown; typing looks for another one. */
export function CompanySearch({ votes, company, onPick }: { votes: Votes; company: Company | null; onPick: (key: string) => void }) {
  const [text, setText] = useState<string | null>(null); // null: nobody is typing
  const [at, setAt] = useState(0);
  const list = useId();
  const hits = text?.trim() ? searchCompanies(votes, text) : [];
  const open = Boolean(text?.trim());
  const pick = (key: string) => { setText(null); onPick(key); };
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") { setText(null); e.stopPropagation(); }
    if (!hits.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setAt((at + 1) % hits.length); }
    if (e.key === "ArrowUp") { e.preventDefault(); setAt((at + hits.length - 1) % hits.length); }
    if (e.key === "Enter") { e.preventDefault(); pick(hits[at].key); }
  };
  return (
    <div className="va-search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setText(null); }}>
      <input type="search" role="combobox" aria-label="Search company or ISIN" placeholder="Search company or ISIN" autoComplete="off" spellCheck={false}
        aria-expanded={open} aria-controls={list} aria-activedescendant={hits.length ? `${list}-${at}` : undefined}
        value={text ?? company?.name ?? ""} onFocus={(e) => e.target.select()} onChange={(e) => { setText(e.target.value); setAt(0); }} onKeyDown={onKeyDown} />
      {open && (
        <div className="va-menu" id={list} role="listbox" aria-label="Companies">
          {hits.map((hit, i) => (
            <button key={hit.key} id={`${list}-${i}`} type="button" role="option" tabIndex={-1} aria-selected={i === at} aria-current={i === at || undefined} ref={i === at ? (el) => el?.scrollIntoView?.({ block: "nearest" }) : undefined}
              onMouseDown={(e) => e.preventDefault()} onClick={() => pick(hit.key)}>{hit.name}{hit.isin && <small>{hit.isin}</small>}</button>
          ))}
          {!hits.length && <p>No company with this name or ISIN.</p>}
        </div>
      )}
    </div>
  );
}

/** How we voted at the company compared with everywhere else, in a sentence. */
export function leadOf(votes: Votes, selected: Selected, company: Company, year: string[] | undefined): string {
  const own = totals(selected);
  const share = shareOf(own);
  if (share === null) return "No meeting of this company in the selected year.";
  const sector = sectorOf(votes, company, year);
  const inSector = sector && shareOf(totals(sector));
  const filed = company.source === FILED;
  return `${filed ? "The index fund" : "We"} voted against management on ${own.against} of ${own.items} items (${percent(share)}). ${filed ? "Its" : "Our"} average across all companies is ${percent(averageOf(votes, company, year)!)}${inSector === null ? "" : `, and ${percent(inSector)} for ${company.sector} in ${company.region}`}.`;
}

/** Who the company is, and how we voted there compared with everywhere else. */
export function CompanyHead({ votes, selected, company, year, names, brief = false }: { votes: Votes; selected: Selected; company: Company; year: string[] | undefined; names: NameOf; /** The number of funds instead of their names. */ brief?: boolean }) {
  const filed = company.source === FILED;
  const facts = [company.sector, company.country && names("country", company.country), company.isin, company.funds.length > 0 && `held by ${brief && company.funds.length > 3 ? `${company.funds.length} funds` : company.funds.join(", ")}`].filter(Boolean);
  return (
    <header className="va-company">
      <h2 className="ui-company"><CompanyLogo company={company.isin} name={company.name} size="page" /><span>{company.name}</span></h2>
      <p>{facts.join(GAP)}</p>
      <p className="va-lead">{leadOf(votes, selected, company, year)}</p>
      {filed && <p>These are the filed votes of the index fund. The filing names no reasons.</p>}
    </header>
  );
}
