import { ScreenHead } from "../../components/ScreenHead";
import { EmptyCard } from "../../components/EmptyCard";
import { Select } from "../../components/ui/Select";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchInAddress } from "../../lib/useAddressSearch";
import { companyHref, fmtPct, redlineCoverage, redlineState, workbench, type CompanyRow, type CompanyTab } from "../../lib/transitionWorkbench";
import "../../styles/barriersPlans.css";
import { LoadError } from "../../components/LoadError";

type Order = "gap" | "name";
const ALL = "";
const gapOf = (r: CompanyRow) => (r.walk_talk.walk_pct == null || r.walk_talk.talk_pct == null ? null : r.walk_talk.talk_pct - r.walk_talk.walk_pct);
/** Says minus does, largest first; a company without both values comes last. */
const byGap = (a: CompanyRow, b: CompanyRow) => (gapOf(b) ?? -Infinity) - (gapOf(a) ?? -Infinity) || a.company.localeCompare(b.company);

/** Plan Assessments (`#/transition/plans`): what each company says in its transition plan and what it does, one row each on a line from 0 to 100 %.
 * Every cell opens the company page on the tab that holds its detail. */
export function PlanAnalysis() {
  const q = useQuery({ queryKey: ["transition", "analysis"], queryFn: workbench.analysis });
  const [sector, setSector] = useState(ALL);
  const [breached, setBreached] = useState(false);
  const [talkHeavy, setTalkHeavy] = useState(false);
  const [search, setSearch] = useSearchInAddress();
  const [order, setOrder] = useState<Order>("gap");
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const shown = (q.data?.companies ?? []).filter((r) =>
      (!sector || r.sector === sector) &&
      (!breached || r.redlines.breached > 0) &&
      (!talkHeavy || (gapOf(r) ?? 0) > 30) &&
      (!needle || r.company.toLowerCase().includes(needle) || r.issuer_ref.toLowerCase().includes(needle)));
    return shown.sort(order === "gap" ? byGap : (a, b) => a.company.localeCompare(b.company));
  }, [q.data, sector, breached, talkHeavy, search, order]);
  const t = q.data?.tiles;
  const covered = redlineCoverage(q.data?.companies ?? []);
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle title="Plan Assessments" lead="What each company says in its transition plan, and what it does." />
      {q.isError && <LoadError what="The plan assessments" error={q.error} />}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {t && (
        <div className="stat-tile-grid">
          <Tile value={String(t.in_scope)} label="Companies" />
          <Tile value={fmtPct(t.avg_walk_pct)} label="Does, on average" />
          <Tile value={fmtPct(t.avg_talk_pct)} label="Says, on average" />
          <Tile value={String(t.redline_breaches)} label="Red lines crossed" note={covered.checked < covered.known ? `${covered.checked} of ${covered.known} companies checked` : undefined} />
          <Tile value={fmtPct(t.avg_coverage_pct)} label="Questions answered" />
        </div>
      )}
      {q.data && (q.data.companies.length === 0 ? (
        <EmptyCard title="No companies in scope yet" text="A company appears here once an analyst enters its plan inputs (indicators, levers, red lines) or Argus extracts them with the transition presets.">
          <a href="#/argus/new/transition_plan">Extract transition plans in Argus</a>
        </EmptyCard>
      ) : (
        <>
          <div className="toolbar ti-filters" role="group" aria-label="Filters">
            <input type="search" className="ti-search" placeholder="Company" aria-label="Search companies" value={search} onChange={(e) => setSearch(e.target.value)} />
            <Select name="Sector" value={sector} onChange={setSector} options={[{ value: ALL, label: "All sectors" }, ...q.data.sectors.map((s) => ({ value: s, label: s }))]} />
            <div className="chips ti-flags" role="group" aria-label="Show only">
              <button type="button" aria-pressed={breached} onClick={() => setBreached(!breached)}>Red line crossed</button>
              <button type="button" aria-pressed={talkHeavy} onClick={() => setTalkHeavy(!talkHeavy)}>Says far more than it does</button>
            </div>
            <div className="ti-view">
              <span className="ti-legend" aria-hidden="true"><i className="ti-key ti-key-does" />Does (walk) <i className="ti-key ti-key-says" />Says (talk)</span>
              <div className="seg" role="group" aria-label="Order">
                <button type="button" aria-pressed={order === "gap"} onClick={() => setOrder("gap")}>Largest gap</button>
                <button type="button" aria-pressed={order === "name"} onClick={() => setOrder("name")}>Name</button>
              </div>
            </div>
          </div>
          <div className="table-wrap scroll-box ti-plans-box">
            <table className="data-table ti-matrix ti-plans phone-rows">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>0 to 100 %</th>
                  <th className="num">Does</th>
                  <th className="num">Says</th>
                  <th className="num">Capex to pathway</th>
                  <th className="num">Hard-tech abatement</th>
                  <th className="num">Red lines</th>
                  <th className="num">Answered</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => <CompanyLine key={r.issuer_ref} r={r} />)}
                {rows.length === 0 && <tr><td colSpan={8} className="muted">No company matches these filters.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      ))}
    </div>
  );
}

function Tile({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="stat-tile">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
      {note && <span className="stat-note">{note}</span>}
    </div>
  );
}


/** Two points on one line from 0 to 100 %: what the company does (filled) and what it says (open). */
export function Dumbbell({ does, says }: { does: number | null; says: number | null }) {
  if (does == null && says == null) return <span className="muted">Not answered yet</span>;
  const at = (v: number) => `${Math.max(0, Math.min(100, v))}%`;
  const [lo, hi] = does != null && says != null ? [Math.min(does, says), Math.max(does, says)] : [null, null];
  return (
    <span className="ti-line" role="img" aria-label={`Does ${fmtPct(does)}, says ${fmtPct(says)}`}>
      {lo != null && hi != null && <i className="ti-span" style={{ left: at(lo), width: `${Math.max(0, Math.min(100, hi) - Math.max(0, lo))}%` }} />}
      {does != null && <i className="ti-pt ti-pt-does" style={{ left: at(does) }} />}
      {says != null && <i className="ti-pt ti-pt-says" style={{ left: at(says) }} />}
    </span>
  );
}

/** One company: its cells open the company page on the tab that holds the detail, and the tip says what the cell stands for. */
function CompanyLine({ r }: { r: CompanyRow }) {
  const { walk_pct: walk, talk_pct: talk } = r.walk_talk;
  const { gap_pp: gap } = r.capex;
  const gapText = gap == null ? "—" : `${gap > 0 ? "+" : ""}${gap} pp`;
  const capex = `${gap == null ? "" : `${gapText} to the pathway: `}${fmtPct(r.capex.actual_pct)} of capex, the ${r.capex.benchmark_status === "ratified" ? "ratified " : ""}pathway asks for ${fmtPct(r.capex.benchmark_pct)}`;
  const state = redlineState(r.redlines);
  const redlines = [`${r.redlines.breached} crossed`, `${r.redlines.flags} flag${r.redlines.flags === 1 ? "" : "s"}`, r.redlines.barrier_rating && `Tech ${r.redlines.barrier_rating}`].filter(Boolean).join(", ");
  const abatement = r.abatement_on_l_or_m_tech_pct == null ? "—" : fmtPct(r.abatement_on_l_or_m_tech_pct);
  const abatementTip = r.abatement_on_l_or_m_tech_pct != null ? abatement : r.lever_count === 0 ? "No levers" : "The plan states no share per lever";
  const presets = Object.entries(r.coverage.presets).map(([id, p]) => `${id.replace(/^(sch_)?transition_/, "").replace(/_/g, " ")} ${fmtPct(p.pct)}`).join(", ");
  const cell = (tab: CompanyTab, name: string, tip: string, label: string, children: React.ReactNode) => (
    <td className="num" data-label={label}><a className="ti-cell" href={companyHref(r.issuer_ref, tab)} title={tip} aria-label={`${r.company}: ${name}, ${tip}`}>{children}</a></td>
  );
  return (
    <tr>
      <td>
        <a href={companyHref(r.issuer_ref)} className="ti-company">{r.company}</a>
        <div className="muted ti-sub">{[r.sector, r.region].filter(Boolean).join(", ")}</div>
      </td>
      <td data-label="0 to 100 %"><Dumbbell does={walk} says={talk} /></td>
      {cell("overview", "does", `does ${fmtPct(walk)}`, "Does", fmtPct(walk))}
      {cell("overview", "says", `says ${fmtPct(talk)}`, "Says", fmtPct(talk))}
      {cell("money", "capex and pathway", capex, "Capex to pathway", gap == null ? gapText : <span className={gap < 0 ? "ti-gap-neg" : undefined}>{gapText}</span>)}
      {cell("actions", "abatement on technology with low or moderate feasibility", abatementTip, "Hard-tech abatement", abatement)}
      {cell("redlines", "red lines, flags and barriers", state.tip ?? redlines, "Red lines", state.kind === "crossed" ? <span className="ti-breach">{state.text}</span> : state.kind === "flags" ? state.text : <span className="muted">{state.text}</span>)}
      {cell("questions", "questions answered", [fmtPct(r.coverage.pct), presets].filter(Boolean).join(": "), "Answered", fmtPct(r.coverage.pct))}
    </tr>
  );
}
