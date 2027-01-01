import { useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { LoadError } from "../../../components/LoadError";
import type { S } from "../../../types";
import { dayText } from "../release/format";
import { secNumberOf, useAnnualReport, useStoredFilings } from "./companyQueries";
import { webUrl } from "./ledgerFormat";
import { KIND_NAMES, SECTION_NAMES, blocksOf, cutAtMatches, evenRows, reportText, sectionOf, sourceText, votesText, wordsText, type Block, type FilingKind, type Report, type SectionName } from "./secFilings";
import "./companyFilings.css";
import { GAP } from "../../../lib/gap";

const AtSec = ({ url }: { url: string }) => {
  const safe = webUrl(url);
  return safe ? <a href={safe} target="_blank" rel="noopener noreferrer">Open at SEC</a> : null;
};
const Loading = () => <p className="muted loading" role="status">Loading…</p>;

type Mark = (text: string) => ReactNode;

function BlockView({ block, mark }: { block: Block; mark: Mark }) {
  if (block.kind === "heading") return <h3>{mark(block.text)}</h3>;
  if (block.kind === "text") return <p>{mark(block.text)}</p>;
  return <div className="cf-table"><table><tbody>{evenRows(block.rows).map((r, i) => <tr key={i}>{r.map((c, n) => <td key={n} colSpan={r.length === 1 ? 99 : undefined}>{mark(c)}</td>)}</tr>)}</tbody></table></div>;
}

/** A section's text with every place of `query` marked; the one at `at` is scrolled to. */
function SectionText({ text, query, at, onCount }: { text: string; query: string; at: number; onCount: (n: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const marks = [...(box.current?.querySelectorAll("mark") ?? [])];
    onCount(marks.length);
    marks.forEach((m, i) => m.toggleAttribute("data-current", i === at));
    if (box.current) box.current.scrollTop = marks[at] ? marks[at].offsetTop - box.current.clientHeight / 2 : 0; // the page itself stays where it is
  }, [text, query, at, onCount]);
  const mark: Mark = (t) => cutAtMatches(t, query).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part));
  return <div ref={box} className="cf-text" tabIndex={0} role="region" aria-label="Section text">{blocksOf(text).map((b, i) => <BlockView key={i} block={b} mark={mark} />)}</div>;
}

function Reader({ head, section, report }: { head: S["LedgerHead"]; section: SectionName; report: Report }) {
  const query = useAnnualReport(head, section);
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(0);
  const [found, setFound] = useState(0);
  const shown = query.data?.sections.find((s) => s.name === section);
  const filing = report.filing!;
  return (
    <div className="cf-reader" data-box="card">
      <h2 className="visually-hidden">{SECTION_NAMES[section]}</h2>
      <div className="cf-bar">
        <input type="search" aria-label="Search in this section" placeholder="Search in this section" value={typed} onChange={(e) => { setTyped(e.target.value); setAt(0); }} />
        <span role="status">{typed.trim().length < 2 ? "" : found ? `${at + 1} of ${found}` : "No match"}</span>
        {found > 1 && <button type="button" className="secondary" onClick={() => setAt((at + 1) % found)}>Next</button>}
        <span className="muted cf-source">{sourceText(filing)}{filing.report_date && `, year to ${dayText(filing.report_date)}`}{GAP}<AtSec url={filing.url} /></span>
      </div>
      {query.isError ? <LoadError what="The section" error={query.error} /> : !shown ? <Loading />
        : shown.status === "not_found" ? <div className="cf-text"><p className="muted">This report has no section of its own for {SECTION_NAMES[section].toLowerCase()}.</p></div>
          : <SectionText text={shown.text} query={typed} at={at} onCount={setFound} />}
    </div>
  );
}

function AnnualReport({ head }: { head: S["LedgerHead"] }) {
  const [params, setParams] = useSearchParams();
  const section = sectionOf(params.get("section"));
  const query = useAnnualReport(head);
  if (query.isError) return <LoadError what="The annual report" error={query.error} />;
  if (!query.data) return <Loading />;
  if (!query.data.filing) return <p className="muted">No annual report stored yet.</p>;
  return (
    <div className="cf-report">
      <div className="cf-sections" role="group" aria-label="Sections">
        {query.data.sections.map((s) => (
          <button key={s.name} type="button" aria-current={s.name === section || undefined} onClick={() => setParams({ section: s.name }, { replace: true })}>
            {SECTION_NAMES[s.name]}<small>{s.status === "not_found" ? "no section of its own" : wordsText(s.characters)}</small>
          </button>
        ))}
      </div>
      <Reader key={section} head={head} section={section} report={query.data} />
    </div>
  );
}

function AllFilings({ head }: { head: S["LedgerHead"] }) {
  const [kind, setKind] = useState<FilingKind | "all">("all");
  const { data, error } = useStoredFilings(head);
  if (error) return <LoadError what="The filings" error={error} />;
  if (!data) return <Loading />;
  if (!data.as_of) return <p className="muted">No filings stored yet.</p>;
  const of = (k: FilingKind | "all") => (k === "all" ? data.filings : data.filings.filter((f) => f.kind === k));
  const kinds = (["all", ...Object.keys(KIND_NAMES)] as (FilingKind | "all")[]).filter((k) => k === "all" || of(k).length > 0);
  return (
    <>
      <div className="chips" role="group" aria-label="Kind of filing">
        {kinds.map((k) => <button key={k} type="button" aria-pressed={k === kind} onClick={() => setKind(k)}>{k === "all" ? "All" : KIND_NAMES[k]} <span className="mono">{of(k).length}</span></button>)}
      </div>
      <div className="scroll-box cf-list" tabIndex={0} role="region" aria-label="Filings">
        <table className="co-table phone-rows">
          <thead><tr><th scope="col">Filed</th><th scope="col">Form</th><th scope="col">What it reports</th><th scope="col"><span className="visually-hidden">Link</span></th></tr></thead>
          <tbody>
            {of(kind).map((f) => (
              <tr key={f.accession}>
                <td data-label="Filed" className="cf-day">{dayText(f.filed_at)}</td>
                <td data-label="Form" className="mono">{f.form}</td>
                <td data-name>{reportText(f)}{data.vote_on_pay?.accession === f.accession && <span className="muted cf-vote">{votesText(data.vote_on_pay.support_pct)}</span>}</td>
                <td><AtSec url={f.url} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">Since {dayText(data.since)}. List of {dayText(data.as_of)}.</p>
    </>
  );
}

const VIEWS = [["report", "Annual report"], ["list", "All filings"]] as const;

/** The Filings tab (spec sec-filings, slice 2): the annual report's own words by section, and every filing kept, by kind. `?view=list` and
 * `?section=` name what is open. */
export function CompanyFilings({ head }: { head: S["LedgerHead"] }) {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "list" ? "list" : "report";
  if (!secNumberOf(head)) return <><h2>No SEC filings</h2><p className="muted">{head.name} has no SEC number, so ARP knows of no filings with SEC.</p></>;
  return (
    <div className="cf-page">
      <div className="seg" role="group" aria-label="View">
        {VIEWS.map(([id, text]) => <button key={id} type="button" aria-pressed={id === view} onClick={() => setParams(id === "list" ? { view: "list" } : {}, { replace: true })}>{text}</button>)}
      </div>
      {view === "list" ? <AllFilings head={head} /> : <AnnualReport head={head} />}
    </div>
  );
}
