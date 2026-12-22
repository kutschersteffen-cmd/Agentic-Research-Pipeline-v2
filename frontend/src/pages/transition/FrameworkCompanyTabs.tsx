import { PILLARS } from "../../lib/frameworks";
import { cellHref } from "../../lib/frameworkBarriers";
import { CLIMATE_FRAMEWORK, oneDecimal, ratingWord, type CompanyDetail } from "../../lib/frameworkAssess";
import "../../styles/planAssessment.css";

/** The tabs of the company screen that read the framework's engine (spec design-studio-part2, slice 9). */

const readiness = (n: number) => (Number.isInteger(n) ? n.toFixed(1) : String(n));

/** Credibility, one line per fired rule, the final score, then the grade and the conclusion. */
export function ScoreLine({ d }: { d: CompanyDetail }) {
  const fired = d.rules.filter((r) => r.fired);
  return (
    <>
      <ul className="co-score" aria-label="Score">
        <li>Credibility {oneDecimal(d.credibility)}</li>
        {fired.map((r) => <li key={r.index}>{r.text}: {oneDecimal(r.score_before)} → {oneDecimal(r.score_after)}</li>)}
        <li>Final {oneDecimal(d.final_score)}</li>
      </ul>
      <p>Grade {d.grade ?? "—"} · {d.conclusion}{d.provisional && <span className="pa-tag">Provisional</span>}</p>
    </>
  );
}

/** The score line, then the components and the pillars. */
export function Overview({ d, frameworkId }: { d: CompanyDetail; frameworkId: string }) {
  const unscored = d.components.every((c) => c.score == null);
  return (
    <>
      <div className="card ti-card"><ScoreLine d={d} /></div>
      <div className="card ti-card">
        <h2>Components</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Component</th><th>Weight</th><th>Score</th></tr></thead>
            <tbody>
              {d.components.map((c) => (
                <tr key={c.id}><td>{c.name}</td><td className="mono">{c.weight}</td><td className="mono">{c.score == null ? "No score" : oneDecimal(c.score)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        {unscored
          ? <p className="muted">No component has points yet; credibility uses walk and talk.</p>
          : <p className="muted">Component points come from the framework's metrics. <a href={frameworkId === CLIMATE_FRAMEWORK ? "#/transition/scorecard" : `#/transition/scorecard?fw=${frameworkId}`}>Open Scoring</a></p>}
      </div>
      <div className="card ti-card">
        <h2>Pillars</h2>
        <ul className="co-pillars">
          {PILLARS.map(([key, label]) => (
            <li key={key}><span className="pd" data-rating={d.pillars[key] ?? "none"} aria-hidden="true" /> {label} {ratingWord(d.pillars[key])}</li>
          ))}
        </ul>
      </div>
    </>
  );
}

/** One row per plan action with the rating and criterion of each pillar, its environment, readiness and feasibility. */
export function ActionsAndBarriers({ d, frameworkId }: { d: CompanyDetail; frameworkId: string }) {
  if (d.actions.length === 0) return <p className="muted">No plan actions recorded.</p>;
  return (
    <div className="card ti-card">
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr><th>Action</th><th>Region</th><th>Status</th><th>Share</th>{PILLARS.map(([key, label]) => <th key={key}>{label}</th>)}<th>Environment</th><th>Readiness</th><th>Feasibility</th></tr>
          </thead>
          <tbody>
            {d.actions.map((a, i) => {
              const region = a.region ?? d.region;
              return (
                <tr key={i}>
                  <td>{a.name ?? "—"}</td>
                  <td>{region ?? "—"}</td>
                  <td>{a.status ?? "—"}</td>
                  <td className="mono">{a.promised_abatement_share ?? "—"}</td>
                  {PILLARS.map(([key]) => {
                    const { rating, criterion_code: code } = a.pillars[key];
                    return (
                      <td key={key}>
                        <span className="pd" data-rating={rating ?? "none"} aria-hidden="true" /> {ratingWord(rating)}
                        {code && <> {region ? <a className="mono" href={cellHref(code, region, frameworkId)}>{code}</a> : <span className="mono">{code}</span>}</>}
                      </td>
                    );
                  })}
                  <td className="mono">{oneDecimal(a.environment)}</td>
                  <td className="mono">{readiness(a.readiness)}</td>
                  <td className="mono">{oneDecimal(a.feasibility)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p>Feasibility {oneDecimal(d.feasibility)}{d.feasibility_tier && ` (${d.feasibility_tier})`}, {oneDecimal(d.blocked_share_pct)} % of promised abatement faces a blocking barrier.</p>
    </div>
  );
}
