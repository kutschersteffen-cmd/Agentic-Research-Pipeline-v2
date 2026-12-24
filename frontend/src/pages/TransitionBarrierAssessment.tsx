import { ScreenHead } from "../components/ScreenHead";
import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { RunProgress } from "../components/RunProgress";
import { RATING_CLASS, RATING_LABEL, RATING_WORD, REFRESH_OFF_NOTE, cellHash, errorDetail } from "../lib/barrier";
import { useRunOutcome } from "../lib/poll";
import { BarrierCellDetail } from "./BarrierCellDetail";
import type { BarrierCriterionDetail, BarrierMatrix, BarrierRating } from "../types";
import "../styles/barriersPlans.css";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

type Pillar = BarrierMatrix["criteria"][number]["category"];
const PILLARS: Pillar[] = ["Technology", "Regulation", "Demand & Economics"];
const RATINGS: BarrierRating[] = ["H", "M", "L"];
type Access = BarrierCriterionDetail["sources"][number]["access_pattern"];
const ACCESS: Record<Access, string> = {
  periodic_pdf_report: "Periodic report (PDF)",
  government_agency_publication: "Government publication",
  legal_regulatory_text: "Law or regulation",
  industry_tracker_database: "Industry tracker",
  company_disclosure: "Company disclosure",
  structured_api_or_dashboard: "Data service or dashboard",
};

function CriterionDetail({ detail, refreshEnabled, onClose }: {
  detail: BarrierCriterionDetail; refreshEnabled: boolean; onClose: () => void;
}) {
  const { criterion, scores, sources } = detail;
  const [derived, setDerived] = useState<{ runId: string } | { error: string } | null>(null);
  const outcome = useRunOutcome(derived && "runId" in derived ? derived.runId : null);
  const heading = useRef<HTMLHeadingElement>(null);
  // it opens below the table: bring it into view, or the click looks like it did nothing
  useEffect(() => {
    heading.current?.scrollIntoView({ block: "center" });
    heading.current?.focus({ preventScroll: true });
  }, []);
  async function deriveAll() {
    setDerived(null);
    try {
      setDerived({ runId: (await api.deriveBarrierCells(scores.map((s) => ({ code: s.code, region: s.region })))).run_id });
    } catch (e) {
      setDerived({ error: errorDetail(e as Error) });
    }
  }
  return (
    <div className="card">
      <div className="section-heading">
        <h2 ref={heading} tabIndex={-1}>
          {criterion.code} — {criterion.criterion}
        </h2>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
      <p className="muted">
        {criterion.sector} / {criterion.category}
        {criterion.rule_book_version != null && <> · <span className="mono">rule book v{criterion.rule_book_version}</span></>}
      </p>

      <h3>Why it matters</h3>
      <p>{criterion.rationale}</p>

      <h3>Actions it limits</h3>
      <ul>
        {criterion.actions.map((a) => (
          <li key={a} className="mono">
            {a}
          </li>
        ))}
      </ul>

      <h3>What is measured</h3>
      <p>{criterion.metric}</p>
      <p className="muted">Unit: {criterion.unit}</p>

      <h3>Facts</h3>
      <div className="table-wrap">
        <table className="data-table">
          <tbody>
            {criterion.facts.map((f) => (
              <tr key={f.id}>
                <td>
                  {f.label} <span className="mono muted">{f.id}</span>
                </td>
                <td>{f.definition}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Rating rubric</h3>
      <div className="table-wrap">
        <table className="data-table">
          <tbody>
            {RATINGS.map((r) => (
              <tr key={r}>
                <td>
                  <span className={RATING_CLASS[r]}>{RATING_WORD[r]}</span>
                </td>
                <td>{criterion.rating_rubric[r]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Thresholds</h3>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Threshold</th>
              <th>Value</th>
              <th>Source</th>
              <th>Rationale</th>
            </tr>
          </thead>
          <tbody>
            {criterion.params.map((p) => (
              <tr key={p.id}>
                <td>
                  {p.label} <span className="mono muted">{p.id}</span>
                </td>
                <td className="mono">{p.status === "open" ? "open" : `${p.value}${p.unit ? ` ${p.unit}` : ""}`}</td>
                <td>
                  {p.source ? (
                    <>
                      {p.source.url ? (
                        <a href={p.source.url} target="_blank" rel="noreferrer">
                          {p.source.title}
                        </a>
                      ) : (
                        p.source.title
                      )}
                      {p.source.locator && <span className="muted"> · {p.source.locator}</span>}
                    </>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td>
                  {p.status === "open" ? <>Open question: {p.question}</> : p.rationale}
                  {Object.entries(p.by_region).map(([region, o]) => (
                    <div key={region} className="muted">
                      {region}: <span className="mono">{o.value}</span>
                      {o.source && <> · {o.source.title}</>}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="section-heading">
        <h3>Ratings by region</h3>
        <button type="button" className="secondary" disabled={outcome === "working"} aria-busy={outcome === "working"} onClick={() => void deriveAll()} aria-describedby={refreshEnabled ? undefined : "refresh-off-all"}>
          Derive all regions
        </button>
      </div>
      {!refreshEnabled && <p className="muted" id="refresh-off-all">{REFRESH_OFF_NOTE}</p>}
      {derived && "runId" in derived && outcome === "working" && <p className="loading" role="status">Deriving the regions… <span className="mono">{derived.runId}</span></p>}
      {derived && "runId" in derived && outcome === "finished" && (
        <p role="status">
          Derivation <span className="mono">{derived.runId}</span> finished. <a href={`#/review/transition_barrier_derivation/${encodeURIComponent(derived.runId)}`}>Review the results</a>
        </p>
      )}
      {typeof outcome === "object" && outcome !== null && <p className="error-text" role="alert">Derivation failed: {outcome.error}</p>}
      {derived && "error" in derived && <p className="error-text" role="alert">{derived.error}</p>}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Region</th>
              <th>Rating</th>
              <th>Confidence</th>
              <th>Evidence</th>
              <th>Last verified</th>
            </tr>
          </thead>
          <tbody>
            {scores.map((s) => (
              <tr key={s.region}>
                <td>
                  <a href={cellHash(s.code, s.region)}>{s.region}</a>
                </td>
                <td>
                  <span className={RATING_CLASS[s.rating]}>{RATING_WORD[s.rating]}</span>
                </td>
                <td>{s.confidence}</td>
                <td>{s.evidence}</td>
                <td>{s.last_verified}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Sources ({sources.length})</h3>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Source</th>
              <th>Publisher</th>
              <th>Access pattern</th>
              <th>Refresh cadence</th>
              <th>Where to look</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.key}>
                <td>
                  {s.url ? (
                    <a href={s.url} target="_blank" rel="noreferrer">
                      {s.source_name}
                    </a>
                  ) : (
                    s.source_name
                  )}
                </td>
                <td>{s.publisher}</td>
                <td>{ACCESS[s.access_pattern]}</td>
                <td>{s.refresh_cadence}</td>
                <td>{s.locator}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** The open criterion. Picking another one keeps this one in place until the answer is there; closing forgets it. */
function OpenCriterion({ code, refreshEnabled, onClose }: { code: string; refreshEnabled: boolean; onClose: () => void }) {
  const detail = useQuery({ queryKey: ["barrier-criterion", code], queryFn: () => api.getBarrierCriterionDetail(code), placeholderData: keepPreviousData });
  return (
    <>
      {detail.isError && <LoadError what="The criterion" error={detail.error} />}
      {detail.data && <CriterionDetail key={detail.data.criterion.code} detail={detail.data} refreshEnabled={refreshEnabled} onClose={onClose} />}
    </>
  );
}

/** Every criterion's rating in each region, by pillar; a code opens the criterion below, a rating opens its cell page. */
function BarrierMatrixPage() {
  const matrix = useQuery({ queryKey: ["barrier-matrix"], queryFn: api.getBarrierMatrix });
  const staleness = useQuery({ queryKey: ["barrier-staleness"], queryFn: api.getBarrierStaleness });
  const [code, setCode] = useState<string | null>(null);
  const m = matrix.data;
  return (
    <div className="page scr-page ds-page">
      <ScreenHead
        reportTitle
        title="Transition Barriers"
        lead={m && <>
          How feasible decarbonisation is for {m.sectors.length} hard-to-abate sectors in {m.regions.length} regions, by {m.criteria.length} criteria.{" "}
          <strong>High means few barriers</strong>, so the transition is more feasible.
        </>}
      />
      {matrix.isPending && <p className="muted loading" role="status">Loading…</p>}
      {matrix.isError && <LoadError what="The barriers" error={matrix.error} />}
      {m && (
        <>
          <div className="stat-tile-grid">
            <Tile value={m.distribution.overall.H} label="High feasibility" />
            <Tile value={m.distribution.overall.M} label="Moderate" />
            <Tile value={m.distribution.overall.L} label="Low feasibility" />
            <Tile value={staleness.data?.stale ?? "—"} label={staleness.data ? `Stale (over ${staleness.data.threshold_days} days)` : "Stale"} />
          </div>
          <RatingsByRegion matrix={m} />
          <Matrix matrix={m} onOpen={setCode} />
          {code && <OpenCriterion code={code} refreshEnabled={m.refresh_enabled} onClose={() => setCode(null)} />}
          <SourceRefresh />
        </>
      )}
    </div>
  );
}

function Tile({ value, label }: { value: number | string; label: string }) {
  return (
    <div className="stat-tile">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

/** One H/M/L bar per region in the matrix's own colours, in HTML so the labels stay body-sized at any width. */
function RatingsByRegion({ matrix }: { matrix: BarrierMatrix }) {
  return (
    <section className="card">
      <h2>Ratings by region</h2>
      <ul className="tb-dist">
        {matrix.regions.map((region) => {
          const parts = RATINGS.map((r) => ({ r, n: matrix.distribution[region]?.[r] ?? 0 }));
          return (
            <li key={region}>
              <span>{region}</span>
              <span className="tb-dist-bar" role="img" aria-label={`${region}: ${parts.map((p) => `${p.n} ${RATING_WORD[p.r].toLowerCase()}`).join(", ")}`}>
                {parts.filter((p) => p.n > 0).map((p) => (
                  <span key={p.r} className={`tb-dist-seg ${RATING_CLASS[p.r]}`} style={{ flexGrow: p.n }}>{RATING_WORD[p.r]} {p.n}</span>
                ))}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Matrix({ matrix, onOpen }: { matrix: BarrierMatrix; onOpen: (code: string) => void }) {
  const [pillar, setPillar] = useState<Pillar | "all">("all");
  const rows = matrix.criteria.filter((c) => pillar === "all" || c.category === pillar);
  return (
    <section className="card">
      <div className="section-heading">
        <h2>The matrix</h2>
        <label className="ti-check">
          Pillar
          <select value={pillar} onChange={(e) => setPillar(e.target.value as Pillar | "all")}>
            <option value="all">All pillars</option>
            {PILLARS.map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
      </div>
      <div className="table-wrap scroll-box tb-matrix-box">
        <table className="data-table tb-matrix">
          <thead>
            <tr>
              <th>Criterion</th>
              {matrix.regions.map((r) => <th key={r}>{r}</th>)}
              <th>Sector</th>
              <th>Pillar</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.code}>
                <td><button type="button" className="link-button" title={c.code} onClick={() => onOpen(c.code)}>{c.criterion}</button></td>
                {matrix.regions.map((r) => <RatingCell key={r} code={c.code} region={r} cell={matrix.cells[c.code]?.[r]} />)}
                <td>{c.sector}</td>
                <td>{c.category}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function RatingCell({ code, region, cell }: { code: string; region: string; cell: BarrierMatrix["cells"][string][string] | undefined }) {
  if (!cell) return <td className="muted">—</td>;
  const title = `${RATING_LABEL[cell.rating]}, confidence ${cell.confidence}${cell.stale ? `, stale: last verified ${cell.last_verified}` : ""}`;
  return (
    <td>
      <a href={cellHash(code, region)} title={title} aria-label={`${code}, ${region}: ${title}`}>
        <span className={RATING_CLASS[cell.rating]}>{RATING_WORD[cell.rating]}</span>
        {cell.stale && <span className="badge badge-neutral">stale</span>}
      </a>
    </td>
  );
}

function SourceRefresh() {
  const { data: coverage, error: coverageError } = useQuery({ queryKey: ["barrier-refresh-coverage"], queryFn: api.getBarrierRefreshCoverage });
  const [refreshRunId, setRefreshRunId] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  async function startRefresh() {
    setRefreshError(null);
    try {
      const { run_id } = await api.startBarrierRefreshRun();
      setRefreshRunId(run_id);
    } catch (e) {
      // 409 when ARP_TRANSITION_BARRIER_REFRESH_ENABLED is off -- the common case.
      setRefreshError(errorDetail(e as Error));
    }
  }

  return (
    <div className="card">
      <div className="section-heading">
        <h2>Source refresh</h2>
        <button type="button" onClick={startRefresh}><Icon name="Refresh" />
          Re-check legal sources
        </button>
      </div>
      {coverage && (
        <p className="muted">
          {coverage.automatable} of {coverage.total_sources} sources can be re-checked automatically (
          {coverage.enabled_patterns.join(", ")}). The remaining {coverage.manual} still require manual verification.
        </p>
      )}
      <p className="muted">
        A refresh never rewrites a rating. Anything that looks like a rating change is queued for human review; only
        evidence text and the last-verified date may ever be refreshed automatically.
      </p>
      {(refreshError ?? coverageError) && <p className="error-text" role="alert">{refreshError ?? errorDetail(coverageError!)}</p>}
      {refreshRunId && <RunProgress runId={refreshRunId} runType="transition_barrier_refresh" />}
    </div>
  );
}

/** `#/transitionBarrier` is the matrix; `#/transitionBarrier/cell/<code>/<region>` is one cell. */
export function TransitionBarrierAssessment({ params = [] }: { params?: string[] }) {
  return params[0] === "cell" && params[1] && params[2] ? <BarrierCellDetail key={`${params[1]}/${params[2]}`} code={params[1]} region={params[2]} /> : <BarrierMatrixPage />;
}
