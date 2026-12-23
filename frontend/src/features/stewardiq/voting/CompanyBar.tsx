import { useId, useState, type KeyboardEvent } from "react";
import { averageOf, sectorOf, searchCompanies, shareOf, type Company } from "./company";
import { FILED, totals, type Selected, type Votes } from "./cube";
import { percent, type NameOf } from "./names";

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

/** Who the company is, and how we voted there compared with everywhere else. */
export function CompanyHead({ votes, selected, company, year, names }: { votes: Votes; selected: Selected; company: Company; year: string[] | undefined; names: NameOf }) {
  const own = totals(selected);
  const share = shareOf(own);
  const average = averageOf(votes, company, year);
  const sector = sectorOf(votes, company, year);
  const inSector = sector && shareOf(totals(sector));
  const filed = company.source === FILED;
  const facts = [company.sector, company.country && names("country", company.country), company.isin, company.funds.length > 0 && `held by ${company.funds.join(", ")}`].filter(Boolean);
  return (
    <header className="va-company">
      <h2>{company.name}</h2>
      <p>{facts.join(" · ")}</p>
      <p className="va-lead">
        {share === null ? "No meeting of this company in the selected year."
          : `${filed ? "The index fund" : "We"} voted against management on ${own.against} of ${own.items} items (${percent(share)}). ${filed ? "Its" : "Our"} average across all companies is ${percent(average!)}${inSector === null ? "" : `, and ${percent(inSector)} for ${company.sector} in ${company.region}`}.`}
      </p>
      {filed && <p>These are the filed votes of the index fund. The filing names no reasons.</p>}
    </header>
  );
}
