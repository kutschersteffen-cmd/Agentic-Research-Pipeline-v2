import { ScreenHead } from "../../components/ScreenHead";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PRESET_LABEL, companyHref, fmtPct, segments, workbench, type CompanyRow } from "../../lib/transitionWorkbench";
import { RatingMark, SegBar } from "./marks";
import "../../styles/barriersPlans.css";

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
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {t && (
        <div className="stat-tile-grid">
          <Tile value={String(t.in_scope)} label="In-scope issuers" />
          <Tile value={t.avg_walk_pct == null ? "—" : `${Math.round(t.avg_walk_pct)} · ${Math.round(t.avg_talk_pct ?? 0)}`} label="Avg walk · talk %" />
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
                    <th>Capex vs. ratified pathway</th>
                    <th>Redlines, flags &amp; live barriers</th>
                    <th>Tech-barrier abatement risk</th>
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

function IssuerRow({ r }: { r: CompanyRow }) {
  const { walk_pct: walk, talk_pct: talk } = r.walk_talk;
  const capex = `${fmtPct(r.capex.actual_pct)} vs ${fmtPct(r.capex.benchmark_pct)}`;
  const gap = r.capex.gap_pp == null ? "gap —" : `${r.capex.gap_pp > 0 ? "+" : ""}${r.capex.gap_pp} pp`;
  const redlines = r.redlines.breached > 0 ? `${r.redlines.breached} BREACHED` : "PASS";
  const flags = `${r.redlines.flags} flag${r.redlines.flags === 1 ? "" : "s"}`;
  const abatement = r.abatement_on_l_or_m_tech_pct == null ? "No levers" : `${r.abatement_on_l_or_m_tech_pct}% on L/M`;
  return (
    <tr>
      <td>
        <a href={companyHref(r.issuer_ref)} className="ti-company">{r.company}</a>
        <div className="muted ti-sub">{[r.sector, r.region].filter(Boolean).join(" · ")}</div>
      </td>
      <td>
        <a className="ti-cell" href={companyHref(r.issuer_ref, "walk-talk")} aria-label={`${r.company}: walk ${fmtPct(walk)}, talk ${fmtPct(talk)}`}>
          <span className="ti-walktalk" aria-hidden="true">
            <span className="ti-walk" style={{ width: `${walk ?? 0}%` }} />
            <span className="ti-talk" style={{ width: `${talk ?? 0}%` }} />
          </span>
          <span className="mono">{fmtPct(walk)} · {fmtPct(talk)}</span>
        </a>
      </td>
      <td>
        <a className="ti-cell" href={companyHref(r.issuer_ref, "capex")} aria-label={`${r.company}: capex and pathway, ${capex}, ${gap}`}>
          <span className="mono">{capex}</span>
          <span className={`mono ti-gap${r.capex.gap_pp == null ? " muted" : r.capex.gap_pp < 0 ? " ti-gap-neg" : ""}`}>
            {gap}
          </span>
          {r.capex.benchmark_status === "ratified" && <span className="ti-prov">Ratified pathway</span>}
        </a>
      </td>
      <td>
        <a className="ti-cell" href={companyHref(r.issuer_ref, "redlines")} aria-label={`${r.company}: redlines, flags and barriers, ${redlines}, ${flags}${r.redlines.barrier_rating ? `, Tech ${r.redlines.barrier_rating}` : ""}`}>
          <span className={r.redlines.breached > 0 ? "ti-breach" : "ti-pass"}>{redlines}</span>
          <span className="muted">{flags}</span>
          {r.redlines.barrier_rating && <span>Tech <RatingMark rating={r.redlines.barrier_rating} /></span>}
        </a>
      </td>
      <td>
        <a className="ti-cell" href={companyHref(r.issuer_ref, "actions")} aria-label={`${r.company}: actions and tech barriers, ${abatement}`}>
          <span className="mono">{abatement}</span>
          <SegBar lit={segments(r.abatement_on_l_or_m_tech_pct)} tone="risk" />
        </a>
      </td>
      <td>
        <a className="ti-cell" href={companyHref(r.issuer_ref, "coverage")} aria-label={`${r.company}: coverage ${fmtPct(r.coverage.pct)}`}>
          <span className="mono">{fmtPct(r.coverage.pct)}</span>
          <span className="ti-rail" aria-hidden="true">
            {Object.entries(r.coverage.presets).map(([id, p]) => (
              <span key={id} className={`ti-rail-seg${p.pct >= 100 ? " full" : p.pct > 0 ? " part" : ""}`} title={`${PRESET_LABEL[id] ?? id}: ${fmtPct(p.pct)}`}>
                {PRESET_LABEL[id] ?? id}
              </span>
            ))}
          </span>
        </a>
      </td>
    </tr>
  );
}
