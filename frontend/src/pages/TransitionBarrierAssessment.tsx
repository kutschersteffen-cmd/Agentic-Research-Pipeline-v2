import { ScreenHead } from "../components/ScreenHead";
import { Fold } from "../components/workbench/Fold";
import { Select } from "../components/ui/Select";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { RATING_LABEL, RATING_WORD, cellHash } from "../lib/barrier";
import { REGIONS, fmtPct, proposeCellHref, proposeSectorHref, useCanRatify, workbench, type Criterion, type HistoryEntry, type Matrix, type MatrixCell, type Pathway, type Rating } from "../lib/transitionWorkbench";
import { apiMessage } from "../lib/apiError";
import { BarrierCellDetail } from "./BarrierCellDetail";
import { OpenCriterion } from "./barriers/CriterionDetail";
import { SourceRefresh } from "./barriers/SourceRefresh";
import { CellWorkbench, SectorWorkbench } from "./transition/ProposeChange";
import { StatusMark } from "./transition/marks";
import "../styles/barriersPlans.css";
import { LoadError } from "../components/LoadError";
import { storing } from "../lib/storing";
import { GAP } from "../lib/gap";

const PILLARS = ["Technology", "Regulation", "Demand & Economics"] as const;
const ALL = "";
const RATINGS: Rating[] = ["H", "M", "L"];
const MATRIX_KEY = ["transition", "matrix"] as const;
const PATHWAY_KEY = ["transition", "pathways"] as const;

/** A rating as one word with its mark: a filled square for High, an open one for Moderate, a red one for Low. */
function Mark({ rating }: { rating: Rating }) {
  return <span className={`tb-mark tb-mark-${rating}`}><i aria-hidden="true" />{RATING_WORD[rating]}</span>;
}

/** Hover text of a rating: its confidence, and when it was last verified if that is too long ago. */
const cellTitle = (cell: MatrixCell, old: { stale?: boolean; last_verified?: string } | undefined) =>
  `${RATING_LABEL[cell.rating]}, confidence ${cell.confidence ?? "—"}${old?.stale ? `, stale: last verified ${old.last_verified}` : ""}`;

const cellsOf = (m: Matrix) => m.criteria.flatMap((c) => REGIONS.map((r) => m.cells[c.code]?.[r]).filter((x): x is MatrixCell => !!x));

/** `#/transitionBarrier` (spec new-screens, slice 6): the conditions of sector and region and the sector pathways, two tabs.
 * `?condition=<code>` opens a condition in the panel; `propose/<code>/<region>` and `pathways/<sector>` are the pages of a change;
 * `cell/<code>/<region>` is how one rating is derived. */
export function TransitionBarrierAssessment({ params = [] }: { params?: string[] }) {
  if (params[0] === "cell" && params[1] && params[2]) return <BarrierCellDetail key={`${params[1]}/${params[2]}`} code={params[1]} region={params[2]} />;
  if (params[0] === "propose" && params[1] && params[2]) return <CellWorkbench key={`${params[1]}/${params[2]}`} code={params[1]} region={params[2]} />;
  if (params[0] === "pathways" && params[1]) return <SectorWorkbench key={params[1]} sector={params[1]} />;
  return <BarrierPage />;
}

function BarrierPage() {
  const navigate = useNavigate();
  const query = new URLSearchParams(useLocation().search);
  const tab = query.get("tab") === "pathways" ? "pathways" : "conditions";
  const go = (t: "conditions" | "pathways") => navigate(t === "pathways" ? "/transitionBarrier?tab=pathways" : "/transitionBarrier");
  return (
    <div className="page scr-page ds-page ti-page">
      <ScreenHead
        reportTitle
        title="Transition Barriers"
        lead={tab === "pathways"
          ? "How much of a sector's capital spending must fit the 1.5C pathway. Plan Assessments compare each company with it."
          : <>How feasible decarbonisation is, by sector and region. <strong>High means few barriers.</strong></>}
      />
      <div className="tabs" role="tablist" aria-label="Transition Barriers">
        <button type="button" role="tab" aria-selected={tab === "conditions"} className={tab === "conditions" ? "nav-tab active" : "nav-tab"} onClick={() => go("conditions")}>Conditions</button>
        <button type="button" role="tab" aria-selected={tab === "pathways"} className={tab === "pathways" ? "nav-tab active" : "nav-tab"} onClick={() => go("pathways")}>Sector pathways</button>
      </div>
      {tab === "pathways" ? <SectorPathways /> : <Conditions condition={query.get("condition")} />}
    </div>
  );
}

function Tile({ value, label }: { value: number | string; label: string }) {
  return <div className="stat-tile"><span className="stat-value">{value}</span><span className="stat-label">{label}</span></div>;
}

function Conditions({ condition }: { condition: string | null }) {
  const matrix = useQuery({ queryKey: MATRIX_KEY, queryFn: () => workbench.matrix() });
  const barriers = useQuery({ queryKey: ["barrier-matrix"], queryFn: api.getBarrierMatrix });
  const staleness = useQuery({ queryKey: ["barrier-staleness"], queryFn: api.getBarrierStaleness });
  const m = matrix.data;
  const [sector, setSector] = useState(ALL);
  const [pillar, setPillar] = useState<string>(ALL);
  const rows = useMemo(() => (m?.criteria ?? []).filter((c) => (!sector || c.sector === sector) && (!pillar || c.category === pillar)), [m, sector, pillar]);
  const bySector = useMemo(() => {
    const groups = new Map<string, Criterion[]>();
    for (const c of rows) groups.set(c.sector, [...(groups.get(c.sector) ?? []), c]);
    return [...groups];
  }, [rows]);
  const picked = m?.criteria.find((c) => c.code === condition) ?? null;
  const show = useContext(PanelShowContext);
  useConditionPanel(m, picked, barriers.data?.refresh_enabled ?? false);
  if (matrix.isError) return <LoadError what="The barriers" error={matrix.error} />;
  if (!m) return <p className="muted loading" role="status">Loading…</p>;
  const count = (r: Rating) => cellsOf(m).filter((c) => c.rating === r).length;
  const open = cellsOf(m).filter((c) => c.proposed).length;
  return (
    <>
      <div className="stat-tile-grid">
        <Tile value={count("H")} label="high" />
        <Tile value={count("M")} label="moderate" />
        <Tile value={count("L")} label="low" />
        <Tile value={staleness.data?.stale ?? "—"} label={staleness.data ? `older than ${staleness.data.threshold_days} days` : "older than the limit"} />
      </div>
      <RatingsByRegion matrix={m} />
      <div className="toolbar ti-filters" role="group" aria-label="Filters">
        <Select name="Sector" value={sector} onChange={setSector} options={[{ value: ALL, label: "All sectors" }, ...[...new Set(m.criteria.map((c) => c.sector))].map((s) => ({ value: s, label: s }))]} />
        <div className="chips" role="group" aria-label="Pillar">
          <button type="button" aria-pressed={pillar === ALL} onClick={() => setPillar(ALL)}>All</button>
          {PILLARS.map((p) => <button key={p} type="button" aria-pressed={pillar === p} onClick={() => setPillar(p)}>{p}</button>)}
        </div>
        <span className="muted ti-count">{rows.length} of {m.criteria.length}{open > 0 && `${GAP}${open} open proposal${open === 1 ? "" : "s"}`}</span>
      </div>
      <div className="table-wrap scroll-box tb-matrix-box">
        <table className="data-table tb-conditions phone-rows">
          <thead><tr><th>Condition</th>{REGIONS.map((r) => <th key={r}>{r}</th>)}</tr></thead>
          {bySector.map(([name, criteria]) => (
            <tbody key={name}>
              <tr className="ti-group"><th colSpan={1 + REGIONS.length} scope="rowgroup">{name}</th></tr>
              {criteria.map((c) => (
                <tr key={c.code} aria-selected={c.code === condition}>
                  <td>
                    <a className="tb-condition" href={`#/transitionBarrier?condition=${encodeURIComponent(c.code)}`} title={c.code} onClick={c.code === condition ? () => show() : undefined}>{c.criterion}</a>
                    <div className="muted ti-sub">{c.category}</div>
                  </td>
                  {REGIONS.map((r) => {
                    const cell = m.cells[c.code]?.[r];
                    return (
                      <td key={r} data-label={r} data-testid={`cell-${c.code}-${r}`}>
                        {cell ? (
                          <span title={cellTitle(cell, barriers.data?.cells?.[c.code]?.[r])}>
                            <Mark rating={cell.rating} />
                            {barriers.data?.cells?.[c.code]?.[r]?.stale && <span className="badge badge-neutral">stale</span>}
                            {cell.proposed && <span className="proposed-tag ti-proposed-mark">Proposed {RATING_WORD[cell.proposed.rating ?? cell.rating]}</span>}
                          </span>
                        ) : <span className="muted">—</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          ))}
          {bySector.length === 0 && <tbody><tr><td colSpan={1 + REGIONS.length} className="muted">No condition matches these filters.</td></tr></tbody>}
        </table>
      </div>
      <Fold title="Source refresh" summary="Re-check the legal sources"><SourceRefresh /></Fold>
    </>
  );
}

/** One bar per region with the count of each rating in it. */
function RatingsByRegion({ matrix }: { matrix: Matrix }) {
  return (
    <section aria-labelledby="tb-by-region">
      <h2 id="tb-by-region">Ratings by region</h2>
      <ul className="tb-dist">
        {REGIONS.map((region) => {
          const parts = RATINGS.map((r) => ({ r, n: matrix.criteria.filter((c) => matrix.cells[c.code]?.[region]?.rating === r).length }));
          return (
            <li key={region}>
              <span>{region}</span>
              <span className="tb-dist-bar" role="img" aria-label={`${region}: ${parts.map((p) => `${p.n} ${RATING_WORD[p.r].toLowerCase()}`).join(", ")}`}>
                {parts.filter((p) => p.n > 0).map((p) => <span key={p.r} className={`tb-dist-seg tb-seg-${p.r}`} style={{ flexGrow: p.n }}>{p.n}</span>)}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="tb-legend" aria-hidden="true">{RATINGS.map((r) => <span key={r} className={`tb-mark tb-mark-${r}`}><i />{RATING_WORD[r]}</span>)}</p>
    </section>
  );
}

/** The open condition in the panel: each region's rating with its reason, figure and source, its history and, when a change is proposed, the proposal
 * with `Approve` for an approver. `Propose new rating` opens the change page. The second tab holds the condition itself (what it measures, the rubric, the sources). */
function useConditionPanel(m: Matrix | undefined, c: Criterion | null, refreshEnabled: boolean) {
  const show = useContext(PanelShowContext);
  const navigate = useNavigate();
  const selection = useMemo<PanelSelection | null>(() => {
    if (!m || !c) return null;
    return {
      title: c.criterion,
      detail: `${c.sector}, ${c.category}`,
      clearOnEscape: () => navigate("/transitionBarrier"),
      tabs: {},
      panes: [
        { id: "ratings", label: "Ratings", content: <ConditionRatings matrix={m} criterion={c} /> },
        { id: "condition", label: "Condition", content: <OpenCriterion code={c.code} refreshEnabled={refreshEnabled} /> },
      ],
    };
  }, [m, c, navigate, refreshEnabled]);
  useContextSelection(selection);
  const code = c?.code;
  const showRef = useRef(show); // `show` is a new function each time the panel opens or closes: depending on it would open the panel again right after `Close panel`
  showRef.current = show;
  useEffect(() => { if (code) showRef.current(); }, [code]);
}

function ConditionRatings({ matrix, criterion }: { matrix: Matrix; criterion: Criterion }) {
  return (
    <div className="tb-regions">
      {REGIONS.map((region) => {
        const cell = matrix.cells[criterion.code]?.[region];
        return cell ? <RegionRating key={region} cell={cell} region={region} code={criterion.code} /> : <section key={region}><h3>{region}</h3><p className="muted">No rating.</p></section>;
      })}
    </div>
  );
}

const ORIGIN_LABEL: Record<string, string> = { bundled: "Bundled", agent_draft: "Agent draft", analyst_assessment: "Analyst proposal", ratified: "Approved" };

function RegionRating({ cell, region, code }: { cell: MatrixCell; region: string; code: string }) {
  const qc = useQueryClient();
  const canApprove = useCanRatify();
  const [error, setError] = useState("");
  const history = useQuery({ queryKey: ["transition", "history", "climate_transition", code, region], queryFn: () => workbench.cellHistory(code, region) });
  const approve = () => { setError(""); storing(() => workbench.ratifyCell(code, region)).then(() => qc.invalidateQueries({ queryKey: ["transition"] }), (e: Error) => setError(apiMessage(e))); };
  return (
    <section className="tb-region">
      <h3>{region}</h3>
      <p><Mark rating={cell.rating} /> <StatusMark status={cell.status} /></p>
      {cell.rationale && <p>{cell.rationale}</p>}
      {cell.evidence && <p className="muted">{cell.evidence}</p>}
      <p className="muted ti-sub">{[cell.confidence && `Confidence ${cell.confidence}`, cell.source && `Source: ${cell.source}`].filter(Boolean).join(", ") || "No source named."}</p>
      {cell.proposed && (
        <div className="tb-proposal" data-box="card">
          <p><strong>Proposed: {RATING_WORD[cell.proposed.rating ?? cell.rating]}</strong>, {cell.proposed.origin === "agent_draft" ? "agent draft" : "analyst"}{cell.proposed.by ? ` by ${cell.proposed.by}` : ""}</p>
          {cell.proposed.rationale && <p>{cell.proposed.rationale}</p>}
          {canApprove ? <button type="button" onClick={approve}>Approve</button> : <p className="muted">An approver approves the proposal.</p>}
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="toolbar"><a className="button-link secondary" href={proposeCellHref(code, region)}>Propose new rating</a><a href={cellHash(code, region)}>How this rating is derived</a></p>
      {history.data && history.data.length > 0 && <History entries={history.data} />}
    </section>
  );
}

function History({ entries }: { entries: HistoryEntry[] }) {
  return (
    <details className="tb-history">
      <summary>History ({entries.length})</summary>
      <ol className="ti-history">
        {entries.map((h, i) => (
          <li key={i}>
            <span>{ORIGIN_LABEL[h.origin] ?? h.origin}</span>{" "}
            {h.value && "rating" in h.value && <Mark rating={h.value.rating as Rating} />}
            <span className="muted ti-sub"> {h.by ?? "bundled data"}{h.at ? `, ${h.at.slice(0, 10)}` : ""}{h.rationale ? `: ${h.rationale}` : ""}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** The benchmark per sector as a bar and a share. `Propose change` opens the change page; an approver approves a proposal in the row. */
function SectorPathways() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: PATHWAY_KEY, queryFn: workbench.pathways });
  const canApprove = useCanRatify();
  const show = useContext(PanelShowContext);
  const [picked, setPicked] = useState<string | null>(null);
  const [error, setError] = useState("");
  const p = q.data?.find((x) => x.sector === picked) ?? null;
  const selection = useMemo<PanelSelection | null>(() => p && {
    title: p.sector,
    detail: "Sector pathway",
    clearOnEscape: () => setPicked(null),
    tabs: {},
    panes: [{ id: "sector", label: "Sector", content: <SectorDetail p={p} /> }],
  }, [p]);
  useContextSelection(selection);
  if (q.isError) return <LoadError what="The sector pathways" error={q.error} />;
  if (!q.data) return <p className="muted loading" role="status">Loading…</p>;
  const approve = (sector: string) => { setError(""); storing(() => workbench.ratifyPathway(sector)).then(() => qc.invalidateQueries({ queryKey: ["transition"] }), (e: Error) => setError(apiMessage(e))); };
  return (
    <>
      <div className="table-wrap">
        <table className="data-table tb-pathways phone-rows">
          <thead><tr><th>Sector</th><th>Benchmark</th><th className="num">Share</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {q.data.map((s) => (
              <tr key={s.sector} aria-selected={s.sector === picked}>
                <td data-label="Sector"><button type="button" className="link-button" onClick={() => { setPicked(s.sector); show(); }}>{s.sector}</button></td>
                <td data-label="Benchmark"><span className="tb-bar" role="img" aria-label={`${s.sector}: ${fmtPct(s.low_carbon_capex_pct)}`}><i style={{ width: `${Math.max(0, Math.min(100, s.low_carbon_capex_pct))}%` }} /></span></td>
                <td className="num mono" data-label="Share">
                  {fmtPct(s.low_carbon_capex_pct)}
                  {s.proposed?.low_carbon_capex_pct != null && <span className="proposed-tag ti-proposed-mark"> Proposed {fmtPct(s.proposed.low_carbon_capex_pct)}</span>}
                </td>
                <td className="tb-row-actions">
                  <a className="button-link" href={proposeSectorHref(s.sector)}>Propose change</a>
                  {s.proposed && canApprove && <button type="button" onClick={() => approve(s.sector)}>Approve</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="muted">A new rating takes effect when someone approves the proposal.</p>
    </>
  );
}

/** A sector in the panel: the red lines, the R&D tests, the delivery figures and the sources its proposal cites. */
function SectorDetail({ p }: { p: Pathway }) {
  const cited = Array.isArray(p.proposed?.approved_sources) ? (p.proposed?.approved_sources as { title?: string; doc_id?: string; source_id?: string; page?: number }[]) : [];
  return (
    <div className="tb-sector">
      <p><StatusMark status={p.status} /> {fmtPct(p.low_carbon_capex_pct)} of capital spending in line with the pathway</p>
      <h3>Red lines</h3>
      {p.redlines.length ? <ul>{p.redlines.map((r) => <li key={r.id}>{r.label}</li>)}</ul> : <p className="muted">None.</p>}
      <h3>R&amp;D tests</h3>
      {p.rd_tests.length ? <ul>{p.rd_tests.map((t) => <li key={t.id}>{t.label} <span className="mono">{t.value}%</span></li>)}</ul> : <p className="muted">None.</p>}
      <h3>Delivery figures</h3>
      {p.delivery_kpis.length ? <ul>{p.delivery_kpis.map((k) => <li key={k.id}>{k.label} <span className="mono muted">{k.points.map((x) => `${x.year ?? "—"}: ${x.value}`).join(", ")}</span></li>)}</ul> : <p className="muted">None.</p>}
      <h3>Cited sources</h3>
      {cited.length ? <ul>{cited.map((s, i) => <li key={i}>{s.title ?? s.doc_id ?? s.source_id}{s.page ? <span className="muted"> p. {s.page}</span> : null}</li>)}</ul> : <p className="muted">No source is cited for a proposal.</p>}
    </div>
  );
}
