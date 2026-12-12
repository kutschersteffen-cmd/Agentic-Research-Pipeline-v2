import { ScreenHead } from "../../components/ScreenHead";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { useMe } from "../../lib/reviewer";
import {
  PILLARS, PILLAR_LABEL, matchPillars, type BarrierPillar,
} from "../../lib/transitionFeasibility";
import { activeProject, withProject } from "../../lib/transitionProject";
import {
  PROJECT, REGIONS, REGION_SHORT, citationsOf, fmtPct, workbench,
  type Citation, type Criterion, type MatrixCell, type Pathway, type Rating,
} from "../../lib/transitionWorkbench";
import { DocViewer } from "./DocViewer";
import { RatingMark, StatusMark } from "./marks";
import { ResearchPane } from "./ResearchPane";

type PillarFilter = "all" | BarrierPillar;
const parsePillar = (v: string | null): PillarFilter =>
  v === "regulation" || v === "technology" || v === "demand" || v === "economics" ? v : "all";

const cellHref = (code: string, region: string, projectId = PROJECT) =>
  `#${withProject(`/transition/pathways/cell/${encodeURIComponent(code)}/${encodeURIComponent(region)}`, projectId)}`;
const sectorHref = (sector: string, projectId = PROJECT) =>
  `#${withProject(`/transition/pathways/sector/${encodeURIComponent(sector)}`, projectId)}`;
const KEYS = { matrix: ["transition", "matrix"], pathways: ["transition", "pathways"] } as const;

/** Screen 2 (`#/transition/pathways`): the Feasibility Matrix and Sector Pathways overviews; a cell or a sector
 * opens its full-window research and drafting workbench with the Doc/PDF viewer beside it. */
export function PolicyPathways({ params }: { params: string[] }) {
  const location = useLocation();
  const projectId = activeProject(location.search);
  const [mode, a, b] = params;
  if (mode === "cell" && a && b) return <CellWorkbench code={a} region={b} projectId={projectId} />;
  if (mode === "sector" && a) return <SectorWorkbench sector={a} projectId={projectId} />;
  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Policies & Pathways"]]} title="Policies & Pathways" lead="Live feasibility ratings and sector benchmarks. Analysts propose, approvers ratify; ratified values flow into Plan Analysis, Evidence, Scorecard and Assessments." />
      <div className="sub-nav" role="tablist" aria-label="Mode">
        <a role="tab" aria-selected={mode !== "sectors"} className={mode !== "sectors" ? "nav-tab active" : "nav-tab"} href={`#${withProject("/transition/pathways", projectId)}`}>Regulatory &amp; Transition Barriers</a>
        <a role="tab" aria-selected={mode === "sectors"} className={mode === "sectors" ? "nav-tab active" : "nav-tab"} href={`#${withProject("/transition/pathways/sectors", projectId)}`}>Sector Pathways &amp; Benchmarks</a>
      </div>
      {mode === "sectors" ? <PathwayTable projectId={projectId} /> : <FeasibilityMatrix projectId={projectId} />}
    </div>
  );
}

function FeasibilityMatrix({ projectId }: { projectId: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const searchParams = new URLSearchParams(location.search);
  const pillar = parsePillar(searchParams.get("pillar"));
  const onlyPending = searchParams.get("pending") === "1";
  const q = useQuery({ queryKey: [...KEYS.matrix, projectId], queryFn: () => workbench.matrix(projectId) });
  if (q.isError) return <p className="error-text" role="alert">{(q.error as Error).message}</p>;
  if (!q.data) return <p className="muted" role="status">Loading…</p>;

  const updateSearch = (patch: (p: URLSearchParams) => void) => {
    const next = new URLSearchParams(location.search);
    patch(next);
    const qs = next.toString();
    navigate(`${location.pathname}${qs ? `?${qs}` : ""}`);
  };

  const hasProposed = (c: Criterion) =>
    Object.values(q.data.cells[c.code] ?? {}).some((cell) => cell?.proposed != null);

  const counts: Record<PillarFilter, number> = {
    all: q.data.criteria.length,
    regulation: 0,
    technology: 0,
    demand: 0,
    economics: 0,
  };
  for (const c of q.data.criteria) {
    for (const p of matchPillars(c)) counts[p] += 1;
  }

  const filtered = q.data.criteria.filter(
    (c) => (pillar === "all" || matchPillars(c).includes(pillar)) && (!onlyPending || hasProposed(c)),
  );
  const bySector = new Map<string, Criterion[]>();
  for (const c of filtered) bySector.set(c.sector, [...(bySector.get(c.sector) ?? []), c]);
  const proposed = Object.values(q.data.cells).flatMap((r) => Object.values(r)).filter((c) => c?.proposed).length;

  return (
    <>
      <div className="ti-pillar-bar">
        <div className="ti-pillar-pills" role="group" aria-label="Barrier pillar filter">
          <button
            type="button"
            aria-pressed={pillar === "all"}
            onClick={() => updateSearch((p) => p.delete("pillar"))}
          >
            All pillars ({counts.all})
          </button>
          {PILLARS.map((p) => (
            <button
              key={p}
              type="button"
              aria-pressed={pillar === p}
              onClick={() => updateSearch((sp) => sp.set("pillar", p))}
            >
              {PILLAR_LABEL[p]} ({counts[p]})
            </button>
          ))}
        </div>
        <label className="ti-check">
          <input
            type="checkbox"
            checked={onlyPending}
            onChange={(e) => updateSearch((sp) => { if (e.target.checked) sp.set("pending", "1"); else sp.delete("pending"); })}
          />
          Only awaiting ratification
        </label>
      </div>
      <p className="muted">{filtered.length} of {q.data.criteria.length} criteria × {q.data.regions.length} regions{proposed > 0 && <> · <span className="proposed-tag ti-proposed-mark">{proposed} ✎ Proposed awaiting ratification</span></>}</p>
      <div className="table-wrap">
        <table className="data-table ti-feas">
          <thead><tr><th>Criterion</th><th>Type</th>{REGIONS.map((r) => <th key={r} title={r}>{REGION_SHORT[r]}</th>)}</tr></thead>
          {bySector.size === 0 ? (
            <tbody>
              <tr><td colSpan={2 + REGIONS.length} className="muted">No barrier criteria match the active filters.</td></tr>
            </tbody>
          ) : (
            [...bySector].map(([sector, crits]) => (
              <tbody key={sector}>
                <tr className="ti-group"><th colSpan={2 + REGIONS.length} scope="rowgroup">{sector}</th></tr>
                {crits.map((c) => (
                  <tr key={c.code}>
                    <td className="detail-cell"><span className="mono">{c.code}</span> {c.criterion}{c.status !== "bundled" && <> <StatusMark status={c.status} hasBundled={false} /></>}</td>
                    <td className="muted">{c.category === "Technology" ? "Tech" : c.category === "Regulation" ? "Regulatory" : c.category === "Economics" ? "Economics" : "Demand"}</td>
                    {REGIONS.map((r) => <MatrixCellLink key={r} cell={q.data.cells[c.code]?.[r]} code={c.code} region={r} projectId={projectId} />)}
                  </tr>
                ))}
              </tbody>
            ))
          )}
        </table>
      </div>
    </>
  );
}

function MatrixCellLink({ cell, code, region, projectId }: { cell: MatrixCell | undefined; code: string; region: string; projectId: string }) {
  if (!cell) return <td className="muted">—</td>;
  return (
    <td data-testid={`cell-${code}-${region}`}>
      <a href={cellHref(code, region, projectId)} className="ti-cell-link" aria-label={`${code} ${region}: ${cell.rating}${cell.proposed ? `, proposed ${cell.proposed.rating}` : ""}`}>
        <RatingMark rating={cell.rating} />
        {cell.proposed && <span className="proposed-tag ti-proposed-mark">✎ Proposed {cell.proposed.rating}</span>}
        {!cell.proposed && cell.status === "ratified" && <span className="ti-prov">Ratified</span>}
      </a>
    </td>
  );
}

function PathwayTable({ projectId }: { projectId: string }) {
  const q = useQuery({ queryKey: [...KEYS.pathways, projectId], queryFn: () => workbench.pathways(projectId) });
  if (q.isError) return <p className="error-text" role="alert">{(q.error as Error).message}</p>;
  if (!q.data) return <p className="muted" role="status">Loading…</p>;
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead><tr><th>Sector</th><th>Low-carbon capex benchmark</th><th>R&amp;D tests</th><th>Redlines</th><th>Delivery KPIs</th><th>Status</th></tr></thead>
        <tbody>
          {q.data.map((p) => (
            <tr key={p.sector}>
              <td><a href={sectorHref(p.sector, projectId)}>{p.sector}</a></td>
              <td className="mono">{fmtPct(p.low_carbon_capex_pct)}{p.proposed?.low_carbon_capex_pct != null && <span className="proposed-tag ti-proposed-mark">✎ {fmtPct(p.proposed.low_carbon_capex_pct)}</span>}</td>
              <td className="mono">{p.rd_tests.length}</td>
              <td className="mono">{p.redlines.length}</td>
              <td className="mono">{p.delivery_kpis.length}</td>
              <td><StatusMark status={p.status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The 58/42 full-window layout: research and drafting on the left, the pinned document viewer on the right. */
export function FocusLayout({ back, title, kicker, children, viewer }: { back: [string, string]; title: string; kicker: string; children: React.ReactNode; viewer: React.ReactNode }) {
  return (
    <div className="page ti-page ti-focus scr-page">
      <ScreenHead crumbs={[[back[1], back[0]], [title]]} title={title} id={kicker} />
      <div className="ti-focus-grid">
        <div className="ti-focus-main">{children}</div>
        {viewer}
      </div>
    </div>
  );
}

function useCanRatify() {
  return useMe()?.role === "approver";
}

function CellWorkbench({ code, region, projectId }: { code: string; region: string; projectId: string }) {
  const qc = useQueryClient();
  const matrix = useQuery({ queryKey: [...KEYS.matrix, projectId], queryFn: () => workbench.matrix(projectId) });
  const history = useQuery({ queryKey: ["transition", "history", projectId, code, region], queryFn: () => workbench.cellHistory(code, region, projectId) });
  const [viewing, setViewing] = useState<Citation | null>(null);
  const cell = matrix.data?.cells[code]?.[region as MatrixCell["region"]];
  const crit = matrix.data?.criteria.find((c) => c.code === code);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["transition"] });
  };
  const cited = citationsOf(cell?.proposed?.approved_sources);
  return (
    <FocusLayout
      back={[`#${withProject("/transition/pathways", projectId)}`, "Policies & Pathways"]}
      kicker={`${crit?.sector ?? ""} · ${region}`}
      title={`${code}${crit ? ` · ${crit.criterion}` : ""}`}
      viewer={<DocViewer citation={viewing} docs={cited} onClose={() => setViewing(null)} />}
    >
      {matrix.isError && <p className="error-text" role="alert">{(matrix.error as Error).message}</p>}
      {matrix.data && !cell && <p className="error-text" role="alert">No cell {code} / {region} in this project.</p>}
      {cell && (
        <>
          <div className="card ti-card ti-live">
            <div>
              <p className="ti-sub muted">Live rating</p>
              <p className="ti-figure" data-testid="live-rating"><RatingMark rating={cell.rating} /></p>
            </div>
            {!cell.proposed && <div><StatusMark status={cell.status} /></div>}
            {cell.proposed && (
              <div className="ti-await-box">
                <span className="proposed-tag ti-proposed-mark">✎ Proposed {cell.proposed.rating}</span>
                <span className="muted ti-sub">by {cell.proposed.by} · {cell.proposed.origin === "agent_draft" ? "agent draft" : "analyst"}</span>
              </div>
            )}
          </div>
          {cited.length > 0 && (
            <div className="card ti-card">
              <h2>Cited figures</h2>
              <ul className="ti-cited">
                {cited.map((c, i) => (
                  <li key={i}>
                    <button type="button" className="link-button" onClick={() => setViewing({ ...c })}>“{c.quote || c.title}”</button>
                    <span className="muted ti-sub"> {c.title} · p. {c.page}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <ResearchPane
            agent={{ label: "Barrier Research Agent", run: (sid, ids) => workbench.research.draftBarrier(projectId, sid, ids, { criterion_code: code, region }) }}
            onDraft={refresh}
            onOpen={setViewing}
          />
          <CellForm key={`${projectId}:${cell.rating}:${cell.proposed?.at ?? ""}`} cell={cell} code={code} region={region} projectId={projectId} onSaved={refresh} />
          <History entries={history.data} />
        </>
      )}
    </FocusLayout>
  );
}

function CellForm({ cell, code, region, projectId, onSaved }: { cell: MatrixCell; code: string; region: string; projectId: string; onSaved: () => void }) {
  const start = cell.proposed ?? cell;
  const [rating, setRating] = useState<Rating>((start.rating as Rating) ?? cell.rating);
  const [confidence, setConfidence] = useState(start.confidence ?? "medium");
  const [evidence, setEvidence] = useState(start.evidence ?? "");
  const [rationale, setRationale] = useState(start.rationale ?? "");
  const [error, setError] = useState("");
  const canRatify = useCanRatify();
  const act = (f: () => Promise<unknown>) => { setError(""); f().then(onSaved, (e: Error) => setError(e.message)); };
  return (
    <section className="card ti-card" aria-labelledby="ti-assess">
      <h2 id="ti-assess">Analyst assessment</h2>
      <fieldset className="ti-ratings">
        <legend>Feasibility rating</legend>
        {(["H", "M", "L"] as Rating[]).map((r) => (
          <label key={r} className={rating === r ? "ti-radio on" : "ti-radio"}>
            <input type="radio" name="rating" value={r} checked={rating === r} onChange={() => setRating(r)} /> <RatingMark rating={r} />
          </label>
        ))}
      </fieldset>
      <label>Confidence{" "}
        <select value={confidence} onChange={(e) => setConfidence(e.target.value)}>
          <option value="high">high</option><option value="medium">medium</option><option value="low">low</option>
        </select>
      </label>
      <label className="ti-field">Evidence narrative<textarea rows={3} value={evidence} onChange={(e) => setEvidence(e.target.value)} /></label>
      <label className="ti-field">Rationale<textarea rows={2} value={rationale} onChange={(e) => setRationale(e.target.value)} /></label>
      <div className="toolbar">
        <button type="button" onClick={() => act(() => workbench.proposeCell(code, region, { rating, confidence, evidence: evidence || null, rationale: rationale || null }, projectId))}>Save as proposal</button>
        {cell.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyCell(code, region, projectId))}>Ratify ✎ Proposed {cell.proposed.rating}</button>}
        {cell.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}

const ORIGIN_LABEL: Record<string, string> = { bundled: "Bundled", agent_draft: "Agent Draft", analyst_assessment: "Analyst Proposal", ratified: "Ratified" };

function History({ entries }: { entries: { origin: string; value: Record<string, unknown> | null; by: string | null; at: string; rationale: string | null }[] | undefined }) {
  if (!entries) return null;
  return (
    <section className="card ti-card" aria-labelledby="ti-hist">
      <h2 id="ti-hist">Audit history</h2>
      <ol className="ti-history">
        {entries.map((h, i) => (
          <li key={i}>
            <span className={`ti-origin ti-origin-${h.origin}`}>{ORIGIN_LABEL[h.origin] ?? h.origin}</span>
            {h.value && "rating" in h.value && <RatingMark rating={h.value.rating as Rating} />}
            {h.value && "low_carbon_capex_pct" in h.value && <span className="mono">{fmtPct(h.value.low_carbon_capex_pct as number)}</span>}
            <span className="muted ti-sub">{h.by ?? "bundled data"}{h.at ? ` · ${h.at.slice(0, 16).replace("T", " ")}` : ""}{h.rationale ? ` · ${h.rationale}` : ""}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function SectorWorkbench({ sector, projectId }: { sector: string; projectId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [...KEYS.pathways, projectId], queryFn: () => workbench.pathways(projectId) });
  const [viewing, setViewing] = useState<Citation | null>(null);
  const p = q.data?.find((x) => x.sector === sector);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["transition"] });
  const cited = citationsOf(p?.proposed?.approved_sources);
  return (
    <FocusLayout
      back={[`#${withProject("/transition/pathways/sectors", projectId)}`, "Policies & Pathways"]}
      kicker="Sector pathway & benchmarks"
      title={sector}
      viewer={<DocViewer citation={viewing} docs={cited} onClose={() => setViewing(null)} />}
    >
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.data && !p && <p className="error-text" role="alert">No pathway for {sector}.</p>}
      {p && (
        <>
          <div className="card ti-card ti-live">
            <div><p className="ti-sub muted">Live low-carbon capex benchmark</p><p className="ti-figure">{fmtPct(p.low_carbon_capex_pct)}</p></div>
            {!p.proposed && <div><StatusMark status={p.status} /></div>}
            {p.proposed && <div className="ti-await-box"><span className="proposed-tag ti-proposed-mark">✎ Proposed {fmtPct(p.proposed.low_carbon_capex_pct)}</span><span className="muted ti-sub">by {p.proposed.by}</span></div>}
          </div>
          {cited.length > 0 && (
            <div className="card ti-card">
              <h2>Cited figures</h2>
              <ul className="ti-cited">
                {cited.map((c, i) => <li key={i}><button type="button" className="link-button" onClick={() => setViewing({ ...c })}>“{c.quote || c.title}”</button><span className="muted ti-sub"> {c.title} · p. {c.page}</span></li>)}
              </ul>
            </div>
          )}
          <ResearchPane agent={{ label: "Pathway Research Agent", run: (sid, ids) => workbench.research.draftBenchmark(projectId, sid, ids, sector) }} onDraft={refresh} onOpen={setViewing} />
          <PathwayForm key={`${projectId}:${p.low_carbon_capex_pct}:${p.proposed?.at ?? ""}`} p={p} projectId={projectId} onSaved={refresh} />
          <div className="card ti-card">
            <h2>Benchmark detail</h2>
            <h3>Redlines</h3>
            {p.redlines.length ? <ul>{p.redlines.map((r) => <li key={r.id}>{r.label} <span className="mono muted">{r.fact}</span></li>)}</ul> : <p className="muted">None.</p>}
            <h3>R&amp;D tests</h3>
            {p.rd_tests.length ? <ul>{p.rd_tests.map((t) => <li key={t.id}>{t.label} <span className="mono">{t.value}%</span></li>)}</ul> : <p className="muted">None.</p>}
            <h3>Delivery KPIs</h3>
            {p.delivery_kpis.length ? <ul>{p.delivery_kpis.map((k) => <li key={k.id}>{k.label} <span className="mono muted">{k.points.map((x) => `${x.year ?? "—"}: ${x.value}`).join(" · ")}</span></li>)}</ul> : <p className="muted">None.</p>}
          </div>
        </>
      )}
    </FocusLayout>
  );
}

function PathwayForm({ p, projectId, onSaved }: { p: Pathway; projectId: string; onSaved: () => void }) {
  const [capex, setCapex] = useState(String(p.proposed?.low_carbon_capex_pct ?? p.low_carbon_capex_pct));
  const [error, setError] = useState("");
  const canRatify = useCanRatify();
  useEffect(() => setError(""), [p]);
  const act = (f: () => Promise<unknown>) => { setError(""); f().then(onSaved, (e: Error) => setError(e.message)); };
  const n = Number(capex);
  return (
    <section className="card ti-card" aria-labelledby="ti-bench">
      <h2 id="ti-bench">Benchmark editor</h2>
      <label>Low-carbon capex benchmark (%){" "}<input inputMode="decimal" value={capex} onChange={(e) => setCapex(e.target.value)} className="ti-num" /></label>
      <div className="toolbar">
        <button type="button" disabled={!(capex.trim() && Number.isFinite(n))} onClick={() => act(() => workbench.proposePathway(p.sector, { low_carbon_capex_pct: n }, projectId))}>Save as proposal</button>
        {p.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyPathway(p.sector, projectId))}>Ratify ✎ Proposed</button>}
        {p.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}

