import { oneDecimal, type CompanyDetail } from "../../lib/frameworkAssess";
import "../../styles/planAssessment.css";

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
