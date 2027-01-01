import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { RATING_CLASS, RATING_WORD, REFRESH_OFF_NOTE, cellHash, errorDetail } from "../../lib/barrier";
import { useRunOutcome } from "../../lib/poll";
import type { BarrierCriterionDetail, BarrierRating } from "../../types";
import { LoadError } from "../../components/LoadError";
import { GAP } from "../../lib/gap";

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

/** What one condition is (spec new-screens, slice 6): why it matters, what is measured, the facts, the rating rubric, the thresholds, the
 * ratings by region with `Derive all regions`, and the sources. It is the second tab of the condition's panel. */
function CriterionDetail({ detail, refreshEnabled }: { detail: BarrierCriterionDetail; refreshEnabled: boolean }) {
  const { criterion, scores, sources } = detail;
  const [derived, setDerived] = useState<{ runId: string } | { error: string } | null>(null);
  const outcome = useRunOutcome(derived && "runId" in derived ? derived.runId : null);
  async function deriveAll() {
    setDerived(null);
    try {
      setDerived({ runId: (await api.deriveBarrierCells(scores.map((s) => ({ code: s.code, region: s.region })))).run_id });
    } catch (e) {
      setDerived({ error: errorDetail(e as Error) });
    }
  }
  return (
    <div className="tb-criterion">
      <p className="muted">
        {criterion.sector} / {criterion.category}
        {criterion.rule_book_version != null && <>{GAP}<span className="mono">rule book v{criterion.rule_book_version}</span></>}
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
                      {p.source.locator && <span className="muted">{GAP}{p.source.locator}</span>}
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
                      {o.source && <>{GAP}{o.source.title}</>}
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

/** The criterion of the open condition. */
export function OpenCriterion({ code, refreshEnabled }: { code: string; refreshEnabled: boolean }) {
  const detail = useQuery({ queryKey: ["barrier-criterion", code], queryFn: () => api.getBarrierCriterionDetail(code) });
  return (
    <>
      {detail.isError && <LoadError what="The criterion" error={detail.error} />}
      {detail.data && <CriterionDetail key={detail.data.criterion.code} detail={detail.data} refreshEnabled={refreshEnabled} />}
    </>
  );
}
