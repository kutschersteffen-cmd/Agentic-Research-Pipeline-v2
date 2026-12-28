import type { StageLine } from "./impactApi";
import { amountText, shareText, STAGES } from "./words";

/** Avoided CO₂ figure by figure: whether it has happened, why, and where the documents say so. */
export function StageFigures({ lines, bonds }: { lines: StageLine[]; bonds?: boolean }) {
  return (
    <table className="plain-table gbi-stages">
      <thead><tr><th scope="col">Figure</th><th scope="col">Level</th><th scope="col" className="gbo-num">t a year</th></tr></thead>
      <tbody>
        {lines.map((s) => (
          <tr key={`${s.security_id}:${s.ref}:${s.stage}`}>
            <td>{bonds ? <>{s.bond}<small className="muted gbo-under">{s.label}</small></> : s.label}</td>
            <td>{STAGES[s.stage].name}{s.why && <small className="gbo-under">{s.why}</small>}<small className="muted gbo-under">{s.document}, page {s.page}{s.quote && `: “${s.quote}”`}</small></td>
            <td className="gbo-num"><span className="mono">{amountText(s.amount)}</span>{s.part < 1 && <small className="muted gbo-under">{shareText(s.part)} of the figure</small>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
