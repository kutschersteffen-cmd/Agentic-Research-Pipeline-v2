import { ScreenHead } from "../../components/ScreenHead";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../lib/reviewer";
import {
  PILLARS,
  PILLAR_LABEL,
  PROJECT,
  REGIONS,
  REGION_SHORT,
  citationsOf,
  fmtPct,
  workbench,
  type Citation,
  type Criterion,
  type FourPillarCell,
  type MatrixCell,
  type Pathway,
  type PillarKey,
  type Rating,
} from "../../lib/transitionWorkbench";
import { DocViewer } from "./DocViewer";
import { RatingMark, StatusMark } from "./marks";
import { ResearchPane } from "./ResearchPane";

const cellHref = (code: string, region: string) => `#/transition/pathways/cell/${encodeURIComponent(code)}/${encodeURIComponent(region)}`;
const sectorHref = (sector: string) => `#/transition/pathways/sector/${encodeURIComponent(sector)}`;
const KEYS = {
  matrix: ["transition", "matrix"],
  fourPillar: ["transition", "four-pillar-matrix"],
  pathways: ["transition", "pathways"],
} as const;

/** Screen 2 (`#/transition/pathways`): the 4-Pillar Feasibility Matrix and Sector Pathways overviews; a cell or a sector
 * opens its full-window research and drafting workbench with the Doc/PDF viewer beside it. */
export function PolicyPathways({ params }: { params: string[] }) {
  const [mode, a, b] = params;
  if (mode === "cell" && a && b) return <CellWorkbench code={a} region={b} />;
  if (mode === "sector" && a) return <SectorWorkbench sector={a} />;
  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Policies & Pathways"]]} title="Policies & Pathways" lead="Live 4-pillar feasibility ratings and sector benchmarks. Analysts propose, approvers ratify; ratified values flow into Plan Analysis, Evidence, Scorecard and Assessments." />
      <div className="sub-nav" role="tablist" aria-label="Mode">
        <a role="tab" aria-selected={mode !== "sectors"} className={mode !== "sectors" ? "nav-tab active" : "nav-tab"} href="#/transition/pathways">Regulatory &amp; Transition Barriers</a>
        <a role="tab" aria-selected={mode === "sectors"} className={mode === "sectors" ? "nav-tab active" : "nav-tab"} href="#/transition/pathways/sectors">Sector Pathways &amp; Benchmarks</a>
      </div>
      {mode === "sectors" ? <PathwayTable /> : <FeasibilityMatrix />}
    </div>
  );
}

function FeasibilityMatrix() {
  const fp = useQuery({ queryKey: KEYS.fourPillar, queryFn: workbench.fourPillarMatrix });
  const legacy = useQuery({ queryKey: KEYS.matrix, queryFn: workbench.matrix });
  const [pillarFilter, setPillarFilter] = useState<"all" | PillarKey>("all");

  const hasFourPillar = Boolean(fp.data && Array.isArray(fp.data.indicators) && fp.data.indicators.length > 0);
  if (hasFourPillar && fp.data) {
    const regions = fp.data.regions;
    const filtered = pillarFilter === "all"
      ? fp.data.indicators
      : fp.data.indicators.filter((ind) => ind.pillar === pillarFilter);
    const cellMap = new Map<string, FourPillarCell>();
    for (const c of fp.data.cells) cellMap.set(`${c.indicator_code}:${c.region}`, c);
    const proposedCount = fp.data.cells.filter((c) => c.proposed_rating).length;
    const bySector = new Map<string, typeof filtered>();
    for (const ind of filtered) bySector.set(ind.sector, [...(bySector.get(ind.sector) ?? []), ind]);

    return (
      <>
        <div className="ti-pillar-pills" role="group" aria-label="Filter by pillar">
          <button
            type="button"
            className="ti-pillar-pill"
            aria-pressed={pillarFilter === "all"}
            onClick={() => setPillarFilter("all")}
          >
            All
          </button>
          {PILLARS.map((p) => (
            <button
              key={p}
              type="button"
              className="ti-pillar-pill"
              aria-pressed={pillarFilter === p}
              onClick={() => setPillarFilter(p)}
            >
              {PILLAR_LABEL[p]}
            </button>
          ))}
        </div>
        <p className="muted">
          {filtered.length} indicators × {regions.length} regions
          {proposedCount > 0 && <> · <span className="proposed-tag ti-proposed-mark">{proposedCount} ✎ Proposed awaiting ratification</span></>}
        </p>
        <div className="table-wrap">
          <table className="data-table ti-feas">
            <thead>
              <tr>
                <th>Indicator</th>
                <th>Pillar</th>
                {regions.map((r) => <th key={r} title={r}>{REGION_SHORT[r] ?? r}</th>)}
              </tr>
            </thead>
            {[...bySector].map(([sector, inds]) => (
              <tbody key={sector}>
                <tr className="ti-group"><th colSpan={2 + regions.length} scope="rowgroup">{sector}</th></tr>
                {inds.map((ind) => (
                  <tr key={ind.code}>
                    <td className="detail-cell">
                      <span className="mono">{ind.code}</span> {ind.name}
                    </td>
                    <td className="muted">{PILLAR_LABEL[ind.pillar]}</td>
                    {regions.map((r) => {
                      const c = cellMap.get(`${ind.code}:${r}`);
                      if (!c) return <td key={r} className="muted">—</td>;
                      return (
                        <td key={r} data-testid={`cell-${ind.code}-${r}`}>
                          <a
                            href={cellHref(ind.code, r)}
                            className="ti-cell-link"
                            aria-label={`${ind.code} ${r}: ${c.rating}${c.proposed_rating ? `, proposed ${c.proposed_rating}` : ""}`}
                          >
                            {(c.rating === "H" || c.rating === "M" || c.rating === "L") ? (
                              <RatingMark rating={c.rating as Rating} />
                            ) : (
                              <span className="muted mono">{c.rating}</span>
                            )}
                            {c.proposed_rating && <span className="proposed-tag ti-proposed-mark">✎ Proposed {c.proposed_rating}</span>}
                            {!c.proposed_rating && c.status === "ratified" && <span className="ti-prov">Ratified</span>}
                          </a>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
      </>
    );
  }

  if (legacy.isError) return <p className="error-text" role="alert">{(legacy.error as Error).message}</p>;
  if (!legacy.data) return <p className="muted" role="status">Loading…</p>;
  const bySector = new Map<string, Criterion[]>();
  for (const c of legacy.data.criteria) bySector.set(c.sector, [...(bySector.get(c.sector) ?? []), c]);
  const proposed = Object.values(legacy.data.cells).flatMap((r) => Object.values(r)).filter((c) => c?.proposed).length;
  return (
    <>
      <p className="muted">{legacy.data.criteria.length} criteria × {legacy.data.regions.length} regions{proposed > 0 && <> · <span className="proposed-tag ti-proposed-mark">{proposed} ✎ Proposed awaiting ratification</span></>}</p>
      <div className="table-wrap">
        <table className="data-table ti-feas">
          <thead><tr><th>Criterion</th><th>Type</th>{REGIONS.map((r) => <th key={r} title={r}>{REGION_SHORT[r]}</th>)}</tr></thead>
          {[...bySector].map(([sector, crits]) => (
            <tbody key={sector}>
              <tr className="ti-group"><th colSpan={2 + REGIONS.length} scope="rowgroup">{sector}</th></tr>
              {crits.map((c) => (
                <tr key={c.code}>
                  <td className="detail-cell"><span className="mono">{c.code}</span> {c.criterion}{c.status !== "bundled" && <> <StatusMark status={c.status} hasBundled={false} /></>}</td>
                  <td className="muted">{c.category === "Technology" ? "Tech" : c.category === "Regulation" ? "Regulatory" : "Demand"}</td>
                  {REGIONS.map((r) => <MatrixCellLink key={r} cell={legacy.data.cells[c.code]?.[r]} code={c.code} region={r} />)}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
    </>
  );
}

function MatrixCellLink({ cell, code, region }: { cell: MatrixCell | undefined; code: string; region: string }) {
  if (!cell) return <td className="muted">—</td>;
  return (
    <td data-testid={`cell-${code}-${region}`}>
      <a href={cellHref(code, region)} className="ti-cell-link" aria-label={`${code} ${region}: ${cell.rating}${cell.proposed ? `, proposed ${cell.proposed.rating}` : ""}`}>
        <RatingMark rating={cell.rating} />
        {cell.proposed && <span className="proposed-tag ti-proposed-mark">✎ Proposed {cell.proposed.rating}</span>}
        {!cell.proposed && cell.status === "ratified" && <span className="ti-prov">Ratified</span>}
      </a>
    </td>
  );
}

function PathwayTable() {
  const q = useQuery({ queryKey: KEYS.pathways, queryFn: workbench.pathways });
  if (q.isError) return <p className="error-text" role="alert">{(q.error as Error).message}</p>;
  if (!q.data) return <p className="muted" role="status">Loading…</p>;
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead><tr><th>Sector</th><th>Low-carbon capex benchmark</th><th>R&amp;D tests</th><th>Redlines</th><th>Delivery KPIs</th><th>Status</th></tr></thead>
        <tbody>
          {q.data.map((p) => (
            <tr key={p.sector}>
              <td><a href={sectorHref(p.sector)}>{p.sector}</a></td>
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

function CellWorkbench({ code, region }: { code: string; region: string }) {
  const qc = useQueryClient();
  const fp = useQuery({ queryKey: KEYS.fourPillar, queryFn: workbench.fourPillarMatrix });
  const matrix = useQuery({ queryKey: KEYS.matrix, queryFn: workbench.matrix });
  const history = useQuery({ queryKey: ["transition", "history", code, region], queryFn: () => workbench.cellHistory(code, region) });
  const [viewing, setViewing] = useState<Citation | null>(null);

  const fpCell = Array.isArray(fp.data?.cells)
    ? fp.data.cells.find((c) => c.indicator_code === code && c.region === region)
    : undefined;
  const cell = matrix.data?.cells[code]?.[region as MatrixCell["region"]];
  const crit = matrix.data?.criteria.find((c) => c.code === code);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["transition"] });
  };

  if (fpCell) {
    return (
      <FocusLayout
        back={["#/transition/pathways", "Policies & Pathways"]}
        kicker={`${fpCell.sector} · ${PILLAR_LABEL[fpCell.pillar]} · ${region}`}
        title={`${code} · ${fpCell.indicator_name}`}
        viewer={<DocViewer citation={viewing} docs={[]} onClose={() => setViewing(null)} />}
      >
        <div className="card ti-card ti-live">
          <div>
            <p className="ti-sub muted">Live rating</p>
            <p className="ti-figure" data-testid="live-rating">
              {(fpCell.rating === "H" || fpCell.rating === "M" || fpCell.rating === "L") ? (
                <RatingMark rating={fpCell.rating as Rating} />
              ) : (
                fpCell.rating
              )}
            </p>
          </div>
          <div><StatusMark status={fpCell.status} /></div>
          {fpCell.proposed_rating && (
            <div className="ti-await-box">
              <span className="proposed-tag ti-proposed-mark">✎ Proposed {fpCell.proposed_rating}</span>
              <span className="muted ti-sub">by {fpCell.proposed_by}{fpCell.proposed_rationale ? ` · ${fpCell.proposed_rationale}` : ""}</span>
            </div>
          )}
        </div>
        <FourPillarCellForm key={`${fpCell.rating}:${fpCell.proposed_rating ?? ""}:${fpCell.audit_count}`} cell={fpCell} onSaved={refresh} />
        {fpCell.audit && fpCell.audit.length > 0 && (
          <section className="card ti-card" aria-labelledby="ti-fp-hist">
            <h2 id="ti-fp-hist">Governance Audit ({fpCell.audit.length})</h2>
            <ol className="ti-history">
              {fpCell.audit.map((a, i) => (
                <li key={i}>
                  <span className="ti-origin">{a.action}</span>
                  {a.rating && (a.rating === "H" || a.rating === "M" || a.rating === "L") && <RatingMark rating={a.rating as Rating} />}
                  <span className="muted ti-sub">{a.by} · {a.at.slice(0, 16).replace("T", " ")}{a.rationale ? ` · ${a.rationale}` : ""}</span>
                </li>
              ))}
            </ol>
          </section>
        )}
      </FocusLayout>
    );
  }

  const cited = citationsOf(cell?.proposed?.approved_sources);
  return (
    <FocusLayout
      back={["#/transition/pathways", "Policies & Pathways"]}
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
            agent={{ label: "Barrier Research Agent", run: (sid, ids) => workbench.research.draftBarrier(PROJECT, sid, ids, { criterion_code: code, region }) }}
            onDraft={refresh}
            onOpen={setViewing}
          />
          <CellForm key={`${cell.rating}:${cell.proposed?.at ?? ""}`} cell={cell} code={code} region={region} onSaved={refresh} />
          <History entries={history.data} />
        </>
      )}
    </FocusLayout>
  );
}

function FourPillarCellForm({ cell, onSaved }: { cell: FourPillarCell; onSaved: () => void }) {
  const initialRating: Rating =
    cell.proposed_rating ?? (cell.rating === "H" || cell.rating === "M" || cell.rating === "L" ? (cell.rating as Rating) : "M");
  const [rating, setRating] = useState<Rating>(initialRating);
  const [rationale, setRationale] = useState(cell.proposed_rationale ?? "");
  const [error, setError] = useState("");
  const canRatify = useCanRatify();
  const act = (f: () => Promise<unknown>) => {
    setError("");
    f().then(onSaved, (e: Error) => setError(e.message));
  };
  return (
    <section className="card ti-card" aria-labelledby="ti-fp-assess">
      <h2 id="ti-fp-assess">4-Pillar Barrier Governance</h2>
      <fieldset className="ti-ratings">
        <legend>Proposed rating</legend>
        {(["H", "M", "L"] as Rating[]).map((r) => (
          <label key={r} className={rating === r ? "ti-radio on" : "ti-radio"}>
            <input type="radio" name="fp-rating" value={r} checked={rating === r} onChange={() => setRating(r)} /> <RatingMark rating={r} />
          </label>
        ))}
      </fieldset>
      <label className="ti-field">
        Rationale
        <textarea rows={2} value={rationale} onChange={(e) => setRationale(e.target.value)} />
      </label>
      <div className="toolbar">
        <button
          type="button"
          onClick={() => act(() => workbench.proposeFourPillarCell(cell.indicator_code, cell.region, { proposed_rating: rating, rationale }))}
        >
          Propose
        </button>
        {cell.proposed_rating && canRatify && (
          <>
            <button
              type="button"
              className="secondary"
              onClick={() => act(() => workbench.ratifyFourPillarCell(cell.indicator_code, cell.region, true))}
            >
              Ratify ✎ Proposed {cell.proposed_rating}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => act(() => workbench.ratifyFourPillarCell(cell.indicator_code, cell.region, false))}
            >
              Reject Proposal
            </button>
          </>
        )}
        {cell.proposed_rating && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}

function CellForm({ cell, code, region, onSaved }: { cell: MatrixCell; code: string; region: string; onSaved: () => void }) {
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
        <button type="button" onClick={() => act(() => workbench.proposeCell(code, region, { rating, confidence, evidence: evidence || null, rationale: rationale || null }))}>Save as proposal</button>
        {cell.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyCell(code, region))}>Ratify ✎ Proposed {cell.proposed.rating}</button>}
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

function SectorWorkbench({ sector }: { sector: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: KEYS.pathways, queryFn: workbench.pathways });
  const [viewing, setViewing] = useState<Citation | null>(null);
  const p = q.data?.find((x) => x.sector === sector);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["transition"] });
  const cited = citationsOf(p?.proposed?.approved_sources);
  return (
    <FocusLayout
      back={["#/transition/pathways/sectors", "Policies & Pathways"]}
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
          <ResearchPane agent={{ label: "Pathway Research Agent", run: (sid, ids) => workbench.research.draftBenchmark(PROJECT, sid, ids, sector) }} onDraft={refresh} onOpen={setViewing} />
          <PathwayForm key={`${p.low_carbon_capex_pct}:${p.proposed?.at ?? ""}`} p={p} onSaved={refresh} />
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

function PathwayForm({ p, onSaved }: { p: Pathway; onSaved: () => void }) {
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
        <button type="button" disabled={!(capex.trim() && Number.isFinite(n))} onClick={() => act(() => workbench.proposePathway(p.sector, { low_carbon_capex_pct: n }))}>Save as proposal</button>
        {p.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyPathway(p.sector))}>Ratify ✎ Proposed</button>}
        {p.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}

