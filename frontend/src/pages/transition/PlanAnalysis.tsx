import { ScreenHead } from "../../components/ScreenHead";
import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { PRESET_LABEL, companyHref, fmtPct, workbench, type CompanyRow } from "../../lib/transitionWorkbench";
import "../../styles/barriersPlans.css";
import { LoadError } from "../../components/LoadError";

/** Plan Assessments (`#/transition/plans`, spec barriers-plan-pages): stat tiles, filters and one row per issuer whose cells
 * open the company page on that dimension's tab. */
export function PlanAnalysis() {
  const q = useQuery({ queryKey: ["transition", "analysis"], queryFn: workbench.analysis });
  const [sector, setSector] = useState("");
  const [breached, setBreached] = useState(false);
  const [talkHeavy, setTalkHeavy] = useState(false);
  const [search, setSearch] = useState("");
  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (q.data?.companies ?? []).filter((r) =>
      (!sector || r.sector === sector) &&
      (!breached || r.redlines.breached > 0) &&
      (!talkHeavy || (r.walk_talk.talk_pct ?? 0) - (r.walk_talk.walk_pct ?? 0) > 30) &&
      (!needle || r.company.toLowerCase().includes(needle) || r.issuer_ref.toLowerCase().includes(needle)));
  }, [q.data, sector, breached, talkHeavy, search]);
  const t = q.data?.tiles;
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle title="Plan Assessments" lead="Each issuer's transition plan against the live, ratified barriers and sector pathways. Click a company for its page, or a cell to open that dimension." />
      {q.isError && <LoadError what="The plan assessments" error={q.error} />}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {t && (
        <div className="stat-tile-grid">
          <Tile value={String(t.in_scope)} label="In-scope issuers" />
          <Tile value={fmtPct(t.avg_walk_pct)} label="Walk, on average" />
          <Tile value={fmtPct(t.avg_talk_pct)} label="Talk, on average" />
          <Tile value={String(t.redline_breaches)} label="Active redline breaches" />
          <Tile value={fmtPct(t.avg_coverage_pct)} label="Avg preset coverage" />
        </div>
      )}
      {q.data && (
        <>
          <div className="toolbar ti-filters" role="group" aria-label="Filters">
            <label className="ti-check">
              Sector
              <select value={sector} onChange={(e) => setSector(e.target.value)}>
                <option value="">All sectors</option>
                {q.data.sectors.map((s) => <option key={s}>{s}</option>)}
              </select>
            </label>
            <label className="ti-check"><input type="checkbox" checked={breached} onChange={(e) => setBreached(e.target.checked)} /> Redline breached</label>
            <label className="ti-check"><input type="checkbox" checked={talkHeavy} onChange={(e) => setTalkHeavy(e.target.checked)} /> Talk-heavy gap</label>
            <input type="search" className="ti-search" placeholder="Search issuers" aria-label="Search issuers" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {q.data.companies.length === 0 ? (
            <div className="card ti-empty">
              <h2>No issuers in scope yet</h2>
              <p className="muted">An issuer appears here once an analyst enters its plan inputs (indicators, levers, redlines) or Argus extracts them with the transition presets.</p>
              <a href="#/argus/new/transition_plan">Extract transition plans in Argus →</a>
            </div>
          ) : (
            <div className="table-wrap scroll-box ti-plans-box">
              <table className="data-table ti-matrix">
                <thead>
                  <tr>
                    <th>Issuer</th>
                    <th>Walk / Talk</th>
                    <th>Capex gap to pathway</th>
                    <th>Redlines</th>
                    <th>Abatement on hard tech</th>
                    <th>Coverage</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => <IssuerRow key={r.issuer_ref} r={r} />)}
                  {rows.length === 0 && <tr><td colSpan={6} className="muted">No issuer matches these filters.</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Tile({ value, label }: { value: string; label: string }) {
  return (
    <div className="stat-tile">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

/** One line per issuer: each cell shows its one value, the rest of that dimension stands in the tip and on the page it opens. */
function IssuerRow({ r }: { r: CompanyRow }) {
  const { walk_pct: walk, talk_pct: talk } = r.walk_talk;
  const { gap_pp: gap } = r.capex;
  const gapText = gap == null ? "—" : `${gap > 0 ? "+" : ""}${gap} pp`;
  const capex = `${gap == null ? "" : `${gapText} to the pathway: `}${fmtPct(r.capex.actual_pct)} of capex, the ${r.capex.benchmark_status === "ratified" ? "ratified " : ""}pathway asks for ${fmtPct(r.capex.benchmark_pct)}`;
  const flags = `${r.redlines.flags} flag${r.redlines.flags === 1 ? "" : "s"}`;
  const redlines = [`${r.redlines.breached} breached`, flags, r.redlines.barrier_rating && `Tech ${r.redlines.barrier_rating}`].filter(Boolean).join(", ");
  const abatement = r.abatement_on_l_or_m_tech_pct == null ? "No levers" : fmtPct(r.abatement_on_l_or_m_tech_pct);
  const presets = Object.entries(r.coverage.presets).map(([id, p]) => `${PRESET_LABEL[id] ?? id} ${fmtPct(p.pct)}`).join(", ");
  const cell = (tab: Parameters<typeof companyHref>[1], name: string, tip: string, children: ReactNode) => (
    <td><a className="ti-cell" href={companyHref(r.issuer_ref, tab)} title={tip} aria-label={`${r.company}: ${name}, ${tip}`}>{children}</a></td>
  );
  return (
    <tr>
      <td>
        <a href={companyHref(r.issuer_ref)} className="ti-company">{r.company}</a>
        <div className="muted ti-sub">{[r.sector, r.region].filter(Boolean).join(" · ")}</div>
      </td>
      {cell("walk-talk", "walk and talk", `walk ${fmtPct(walk)}, talk ${fmtPct(talk)}`, <>
        <span className="ti-walktalk" aria-hidden="true">
          <span className="ti-walk" style={{ width: `${walk ?? 0}%` }} />
          <span className="ti-talk" style={{ width: `${talk ?? 0}%` }} />
        </span>
        <span>{fmtPct(walk)} · {fmtPct(talk)}</span>
      </>)}
      {cell("capex", "capex and pathway", capex, gap == null ? gapText : <span className={gap < 0 ? "ti-gap-neg" : undefined}>{gapText}</span>)}
      {cell("redlines", "redlines, flags and barriers", redlines, r.redlines.breached > 0 ? <span className="ti-breach">{r.redlines.breached} breached</span> : r.redlines.flags > 0 ? flags : <span className="muted">none</span>)}
      {cell("actions", "abatement on technology with low or moderate feasibility", abatement, abatement)}
      {cell("coverage", "coverage", [fmtPct(r.coverage.pct), presets].filter(Boolean).join(": "), fmtPct(r.coverage.pct))}
    </tr>
  );
}
