import { ScreenHead } from "../components/ScreenHead";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { RunProgress } from "../components/RunProgress";
import { RATING_CLASS, REFRESH_OFF_NOTE, cellHash, errorDetail } from "../lib/barrier";
import { useRunOutcome } from "../lib/poll";
import { CLIMATE_FRAMEWORK, useFrameworkChoice } from "../lib/frameworkAssess";
import type { Barriers } from "../lib/frameworkBarriers";
import { BarrierCellDetail } from "./BarrierCellDetail";
import { FrameworkBarriers } from "./transition/FrameworkBarriers";
import { FrameworkSwitch } from "./transition/FrameworkSwitch";
import type { BarrierCriterionDetail, BarrierRating, BarrierRefreshCoverage } from "../types";

function CriterionDetail({ detail, refreshEnabled, onClose }: {
  detail: BarrierCriterionDetail; refreshEnabled: boolean; onClose: () => void;
}) {
  const { criterion, scores, sources } = detail;
  const [derived, setDerived] = useState<{ runId: string } | { error: string } | null>(null);
  const outcome = useRunOutcome(derived && "runId" in derived ? derived.runId : null);
  const heading = useRef<HTMLHeadingElement>(null);
  // it opens below the 35-row table: bring it into view, or the click looks like it did nothing
  useEffect(() => {
    heading.current?.scrollIntoView({ block: "center" });
    heading.current?.focus({ preventScroll: true });
  }, [criterion.code]);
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
            {(["H", "M", "L"] as BarrierRating[]).map((r) => (
              <tr key={r}>
                <td>
                  <span className={RATING_CLASS[r]}>{r}</span>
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
        <button type="button" className="secondary" disabled={outcome === "working"} onClick={() => void deriveAll()} aria-describedby={refreshEnabled ? undefined : "refresh-off-all"}>
          Derive all regions
        </button>
      </div>
      {!refreshEnabled && <p className="muted" id="refresh-off-all">{REFRESH_OFF_NOTE}</p>}
      {derived && "runId" in derived && outcome === "working" && <p role="status">Deriving the regions… <span className="mono">{derived.runId}</span></p>}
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
                  <span className={RATING_CLASS[s.rating]}>{s.rating}</span>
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
                <td>{s.access_pattern}</td>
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

/** The framework's own criteria by pillar. Climate transition also keeps the older detail card (with its derive
 * button) of a bundled criterion and the legal-source re-check. */
function BarrierMatrixPage() {
  const { frameworks, chosen, select } = useFrameworkChoice();
  const climate = chosen === CLIMATE_FRAMEWORK;
  const [detail, setDetail] = useState<BarrierCriterionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const legacy = useQuery({ queryKey: ["barrier-matrix-legacy"], queryFn: api.getBarrierMatrix, enabled: climate });
  const sectors = (view: Barriers) => (climate ? [...new Set(view.criteria.map((c) => c.sector))].sort() : frameworks.find((f) => f.framework_id === chosen)?.sectors ?? []);

  async function openCriterion(code: string) {
    try {
      setDetail(await api.getBarrierCriterionDetail(code));
    } catch (e) {
      setError(String(e));
    }
  }

  return (
    <div className="page scr-page ds-page">
      <ScreenHead reportTitle
        crumbs={[["Barriers"]]}
        title="Barriers"
        lead={<>What blocks a company from carrying out its plan, by pillar and region. <strong>Supports means the barrier is low</strong>: the transition is more feasible there.</>}
      />
      <FrameworkSwitch frameworks={frameworks} chosen={chosen} onSelect={(id) => { setDetail(null); select(id); }} />
      {error && <p className="error-text" role="alert">{error}</p>}
      <FrameworkBarriers frameworkId={chosen} sectors={sectors} onOpenBundled={climate ? openCriterion : undefined} />
      {climate && detail && <CriterionDetail detail={detail} refreshEnabled={legacy.data?.refresh_enabled ?? false} onClose={() => setDetail(null)} />}
      {climate && <SourceRefresh />}
    </div>
  );
}

function SourceRefresh() {
  const [coverage, setCoverage] = useState<BarrierRefreshCoverage | null>(null);
  const [refreshRunId, setRefreshRunId] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  useEffect(() => {
    api.getBarrierRefreshCoverage().then(setCoverage).catch((e) => setRefreshError(String(e)));
  }, []);

  async function startRefresh() {
    setRefreshError(null);
    try {
      const { run_id } = await api.startBarrierRefreshRun();
      setRefreshRunId(run_id);
    } catch (e) {
      // 409 when ARP_TRANSITION_BARRIER_REFRESH_ENABLED is off -- the common case.
      setRefreshError(String(e));
    }
  }

  return (
    <div className="card">
      <div className="section-heading">
        <h2>Source refresh</h2>
        <button type="button" onClick={startRefresh}>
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
      {refreshError && <p className="error-text" role="alert">{refreshError}</p>}
      {refreshRunId && <RunProgress runId={refreshRunId} runType="transition_barrier_refresh" />}
    </div>
  );
}

/** `#/transitionBarrier` is the matrix; `#/transitionBarrier/cell/<code>/<region>` is one cell. */
export function TransitionBarrierAssessment({ params = [] }: { params?: string[] }) {
  return params[0] === "cell" && params[1] && params[2] ? <BarrierCellDetail key={`${params[1]}/${params[2]}`} code={params[1]} region={params[2]} /> : <BarrierMatrixPage />;
}
