import { useMemo, useState } from "react";
import { companyKey, fold, select, type Dimension, type Votes } from "./cube";
import type { Change } from "./FilterBar";
import { cleared, type Filters } from "./filters";
import type { NameOf } from "./names";

const CHOICES: { key: Exclude<Dimension, "source">; label: string; all: string }[] = [
  { key: "category", label: "Proposal category", all: "All categories" },
  { key: "pillar", label: "E, S or G", all: "All three" },
  { key: "proponent", label: "Proposed by", all: "Everyone" },
  { key: "country", label: "Market", all: "All markets" },
  { key: "region", label: "Region", all: "All regions" },
  { key: "sector", label: "Sector", all: "All sectors" },
  { key: "meeting_type", label: "Meeting type", all: "All types" },
  { key: "vote", label: "Vote cast", all: "All votes" },
  { key: "topic", label: "New topics", all: "All items" },
  { key: "area", label: "Subject", all: "All subjects" },
  { key: "guideline", label: "Policy guideline", all: "All guidelines" },
];

type ChoiceKey = (typeof CHOICES)[number]["key"];

/** One list per filter, the most frequent value first. `keys`: only these. */
export function FilterSelects({ votes, filters, names, onChange, keys }: { votes: Votes; filters: Filters; names: NameOf; onChange: Change; keys?: readonly ChoiceKey[] }) {
  const { source } = filters;
  const options = useMemo(() => {
    const all = select(votes, { source });
    return new Map(CHOICES.map(({ key }) => [key, fold(all, [key]).sort((a, b) => b.counts.items - a.counts.items).map((g) => g.keys[0])]));
  }, [votes, source]);
  return CHOICES.filter(({ key }) => !keys || keys.includes(key)).map(({ key, label, all }) => (
    <label key={key} className="va-field">{label}
      <select value={filters[key]?.[0] ?? ""} disabled={!options.get(key)!.length} onChange={(e) => onChange({ ...filters, [key]: e.target.value ? [e.target.value] : undefined })}>
        <option value="">{all}</option>
        {options.get(key)!.map((value) => <option key={value} value={value}>{names(key, value)}</option>)}
      </select>
    </label>
  ));
}

/** Every filter of a chart, the companies first. */
export function FilterFields({ votes, filters, names, onChange }: { votes: Votes; filters: Filters; names: NameOf; onChange: Change }) {
  return (
    <>
      <CompanyField votes={votes} chosen={filters.company ?? []} onChange={(company) => onChange({ ...filters, company })} />
      <FilterSelects votes={votes} filters={filters} names={names} onChange={onChange} />
      <label className="va-check"><input type="checkbox" checked={!!filters.against_only} onChange={(e) => onChange({ ...filters, against_only: e.target.checked || undefined })} />Against management only</label>
    </>
  );
}

/** The filters of the whole page, in the right panel. */
export function FiltersPanel({ votes, filters, names, onChange, onDone }: { votes: Votes; filters: Filters; names: NameOf; onChange: Change; onDone: () => void }) {
  return (
    <div className="va-panel">
      <p>The filters apply to every widget of this page.</p>
      <FilterFields votes={votes} filters={filters} names={names} onChange={onChange} />
      <div className="va-actions">
        <button type="button" className="va-button va-main" onClick={onDone}>Done</button>
        <button type="button" className="va-button" onClick={() => onChange(cleared(filters))}>Clear all</button>
      </div>
    </div>
  );
}

const MOST_FOUND = 8;

/** Finds companies by any of their names or their ISIN and adds them to the filter. */
function CompanyField({ votes, chosen, onChange }: { votes: Votes; chosen: string[]; onChange: (companies: string[] | undefined) => void }) {
  const [words, setWords] = useState("");
  const wanted = words.trim().toLowerCase();
  const found = wanted.length < 2 ? [] : votes.companies
    .filter((c) => !chosen.includes(companyKey(c)) && (c.names.some((n) => n.toLowerCase().includes(wanted)) || c.isin?.toLowerCase() === wanted)).slice(0, MOST_FOUND);
  const add = (key: string) => { onChange([...chosen, key]); setWords(""); };
  return (
    <div className="va-field">
      <label className="va-field">Companies
        <input type="search" value={words} placeholder="Name or ISIN" autoComplete="off" onChange={(e) => setWords(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && found.length) add(companyKey(found[0])); }} />
      </label>
      {found.length > 0 && <div className="va-found">{found.map((c) => <button key={companyKey(c)} type="button" onClick={() => add(companyKey(c))}>{c.name}</button>)}</div>}
      {wanted.length > 1 && !found.length && <small>No company found.</small>}
    </div>
  );
}
