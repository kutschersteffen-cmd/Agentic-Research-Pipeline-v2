import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { WidgetChart } from "../../../components/charts/widget/WidgetChart";
import type { Figure } from "../../../components/charts/widget/figure";
import { averageOf, countsBy, everyYear, meetingsOf, peersOf, sectorOf, shareOf, type Company } from "./company";
import { fold, select, totals, type Selected, type Votes } from "./cube";
import { DataTable, VoteDot } from "./DataTable";
import { useDetails, useInFile } from "./openDetails";
import type { Widget } from "./layouts";
import { PEER_CHOICES, type Look } from "./look";
import { count, dateText, percent, type NameOf } from "./names";
import { PartBars, type PartRow } from "./PartBars";
import { ReasonNote, Timeline } from "./Timeline";
import { useAgenda, useVotesOf } from "./useVotesOf";
import { Reason } from "./VoteLines";

/** The widgets that are made for the page of one company. */

export type CompanyProps = { widget: Widget; votes: Votes; selected: Selected; company: Company; names: NameOf; values: boolean; look: Look };

const share = (value: number | null) => (value === null ? "–" : percent(value));
const items = (n: number) => `${count(n)} ${n === 1 ? "item" : "items"}`;
const placeOf = ({ sector, region }: Company) => [sector, region].filter(Boolean).join(", ");

/** The company, its sector in the region, and all our votes, year by year. */
export function AgainstByYear({ widget, votes, company, values }: CompanyProps) {
  const years = everyYear(votes, company);
  const rows = years.map((year) => {
    const sector = sectorOf(votes, company, [year]);
    return { year, own: totals(select(votes, { ...company.filters, year: [year] })), sector: sector && shareOf(totals(sector)), all: averageOf(votes, company, [year]) };
  });
  const inSector = placeOf(company) || "Its sector";
  if (widget.table) {
    return (
      <DataTable label={widget.title} columns={[{ name: "Year" }, ...["Items", "Against", "Share against", "Sector in the region", "All our votes"].map((name) => ({ name, number: true }))]}
        rows={rows.map((r) => ({ key: r.year, cells: [r.year, r.own.items, r.own.against, share(shareOf(r.own)), share(r.sector), share(r.all)] }))} />
    );
  }
  const figure: Figure = {
    title: widget.title, format: percent, short: (v) => `${Math.round(v)}%`, compared: true, overTime: true,
    series: [{ name: "This company", color: 1 }, { name: inSector, color: 0 }, { name: "All our votes", color: 5 }],
    rows: rows.map((r) => ({ key: r.year, label: r.year, values: [shareOf(r.own), r.sector, r.all] })),
  };
  return <WidgetChart type="bar" figure={figure} values={values} />;
}

const REST = { name: "Not against", color: 0 };
const AGAINST = { name: "Against management", color: 1 };

/** Rows of items in parts, as bars or as a table with the same columns. */
function Counted({ widget, first, parts, rows, values }: { widget: Widget; first: string; parts: { name: string; color: number }[]; rows: PartRow[]; values: boolean }) {
  if (!rows.some((r) => r.parts.some(Boolean))) return <p className="wg-note">No votes in this selection.</p>;
  if (!widget.table) return <PartBars title={widget.title} parts={parts} rows={rows} values={values} />;
  return (
    <DataTable label={widget.title} columns={[{ name: first }, ...[...parts.map((p) => p.name), "Items"].map((name) => ({ name, number: true }))]}
      rows={rows.map((r) => ({ key: r.key, cells: [r.label, ...r.parts, r.parts.reduce((a, b) => a + b, 0)] }))} />
  );
}

export function ByCategory({ widget, selected, names, values }: CompanyProps) {
  const rows = countsBy(selected, "category").sort((a, b) => b.against - a.against || b.items - a.items)
    .map((c): PartRow => ({ key: c.key, label: names("category", c.key), parts: [c.against, c.rest], end: `${c.against} of ${c.items}` }));
  return <Counted widget={widget} first="Category" parts={[AGAINST, REST]} rows={rows} values={values} />;
}

export function ByPillar({ widget, selected, names, values }: CompanyProps) {
  const found = countsBy(selected, "pillar");
  const rows = ["E", "S", "G"].map((key): PartRow => {
    const c = found.find((x) => x.key === key) ?? { against: 0, rest: 0, items: 0 };
    return { key, label: names("pillar", key), parts: [c.rest, c.against], end: c.items ? items(c.items) : "No item" };
  });
  return <Counted widget={widget} first="Pillar" parts={[REST, AGAINST]} rows={rows} values={values} />;
}

/** All years, whichever is chosen. A vote for that was against management counts as against. */
export function ByYear({ widget, votes, company, values }: CompanyProps) {
  const found = fold(select(votes, company.filters), ["year", "vote"]);
  const rows = everyYear(votes, company).map((year): PartRow => {
    const own = found.filter((g) => g.keys[0] === year);
    const all = own.reduce((n, g) => n + g.counts.items, 0);
    const against = own.reduce((n, g) => n + g.counts.against, 0);
    const supported = own.filter((g) => g.keys[1] === "for").reduce((n, g) => n + g.counts.items - g.counts.against, 0);
    return { key: year, label: year, parts: [supported, against, all - against - supported], end: all ? items(all) : "No item" };
  });
  return <Counted widget={widget} first="Year" parts={[{ name: "For", color: 0 }, AGAINST, { name: "Other votes", color: 5 }]} rows={rows} values={values} />;
}

export function Peers({ widget, votes, company, names, values, look }: CompanyProps) {
  const { peers, of } = useMemo(() => peersOf(votes, company, look.peers), [votes, company, look.peers]);
  if (peers.length < 2) return <p className="wg-note">No other company of this sector and region has at least 30 items.</p>;
  const note = <p className="wg-note">{`${PEER_CHOICES[look.peers].note} of the ${count(of)} companies in ${placeOf(company)} with at least 30 items. All years.`}</p>;
  if (widget.table) {
    const rows = peers.map((p) => ({ key: p.key, cells: [p.self ? <b key="self">{names("company", p.key)}</b> : names("company", p.key), count(p.items), percent(p.share)] }));
    return <><DataTable label={widget.title} columns={[{ name: "Company" }, { name: "Items", number: true }, { name: "Share against", number: true }]} rows={rows} />{note}</>;
  }
  const figure: Figure = {
    title: widget.title, format: percent, limit: peers.length, series: [{ name: "Share against", color: 0 }],
    rows: peers.map((p) => ({ key: p.key, label: names("company", p.key), values: [p.share], ...(p.self && { color: 1 }) })),
  };
  return <><WidgetChart type="ranking" figure={figure} values={values} />{note}</>;
}

const NOT_KNOWN = "Not in the data";
/** From the votes, and from the register when it knows the company. */
export function MasterData({ company, names }: CompanyProps) {
  const ref = company.isin && `ISIN:${company.isin}`;
  const register = useQuery({ queryKey: ["company", ref], queryFn: () => api.getCompany(ref!), enabled: ref !== null, staleTime: Infinity, retry: false });
  if (register.isLoading) return <p className="wg-note" role="status">Loading the company…</p>;
  const entry = register.data;
  const id = (scheme: string) => entry?.identifiers.find((i) => i.scheme === scheme && !i.valid_to)?.value;
  const failed = register.error && !/^404/.test(register.error.message);
  const facts: [string, string | null | undefined][] = [
    ["Name", company.name], ["ISIN", company.isin], ["Ticker", id("TICKER")], ["CIK", id("CIK")], ["Country", company.country && names("country", company.country)], ["Region", company.region],
    ["Sector", company.sector ?? entry?.sector], ["Industry code (ISIC)", entry?.isic_code], ["End of the fiscal year", entry?.fiscal_year_end], ["Legal identifier (LEI)", id("LEI")],
  ];
  return (
    <>
      <dl className="va-facts">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd data-missing={!value || undefined}>{value || NOT_KNOWN}</dd></div>)}</dl>
      {failed && <p className="error-text" role="alert">The company register could not be read.</p>}
    </>
  );
}

/** In which years each fund voted at a meeting. */
export function FundsHeld({ widget, votes, company }: CompanyProps) {
  const { meetings } = select(votes, company.filters);
  const years = everyYear(votes, company);
  const funds = [...new Set(meetings.flatMap((m) => m.funds))].sort((a, b) => a - b);
  if (!funds.length) return <p className="wg-note">The filing names no single fund.</p>;
  const rows = funds.map((f) => {
    const at = meetings.filter((m) => m.funds.includes(f));
    return { key: `${f}`, cells: [votes.funds[f].name, ...years.map((y) => (at.some((m) => m.date.startsWith(y)) ? <i key={y} className="va-dot va-voted" role="img" aria-label="Voted" /> : "–")), at.length] };
  });
  return <DataTable label={widget.title} columns={[{ name: "Fund" }, ...years.map((name) => ({ name, number: true })), { name: "Meetings", number: true }]} rows={rows} />;
}

export function Agenda({ widget, company, names, look, year }: CompanyProps & { year: string[] | undefined }) {
  const open = useDetails();
  const inFile = useInFile();
  const { loading, error, meetings, meeting } = useAgenda(company, year, look);
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (loading) return <p className="wg-note" role="status">Loading votes…</p>;
  if (!meeting) return <p className="wg-note">No meeting of this company in the selected year.</p>;
  const lines = (inFile ? meetings : [meeting]).flatMap((m) => m.lines).filter((l) => !look.againstOnly || l.against_management);
  if (!lines.length) return <p className="wg-note">{inFile ? "No vote against management." : `No vote against management on ${dateText(meeting.date)}.`}</p>;
  const columns = [{ name: "No.", width: 7 }, { name: "Item", long: true, width: 36 }, { name: "Category", long: true, width: 19 }, { name: "Vote", width: 12 }, { name: "Reason", long: true, width: 26 }];
  const rows = lines.map((line) => ({
    key: line.item_id, onOpen: () => open({ kind: "vote", line }),
    cells: [
      line.item_number ?? "–", line.description || "–", line.categories.map((c) => names("category", c)).join(", ") || "–",
      <span key="vote"><VoteDot against={line.against_management} name={line.against_management ? "Against management" : undefined} />{line.vote ? names("vote", line.vote) : "–"}</span>, <Reason key="reason" line={line} names={names} />,
    ],
  }));
  if (inFile) return <DataTable label={widget.title} columns={[{ name: "Meeting" }, ...columns]} rows={rows.map((r, i) => ({ ...r, cells: [dateText(lines[i].meeting_date ?? ""), ...r.cells] }))} />;
  return <><DataTable label={widget.title} columns={columns} rows={rows} /><ReasonNote /></>;
}

export function VotesAgainst({ widget, company, names, look }: CompanyProps) {
  const { lines, error } = useVotesOf(company);
  const meetings = useMemo(() => meetingsOf(lines ?? []), [lines]);
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (!lines) return <p className="wg-note va-timeline-wait" role="status">Loading votes…</p>;
  return <Timeline title={widget.title} meetings={meetings} names={names} look={look} table={widget.table} />;
}
