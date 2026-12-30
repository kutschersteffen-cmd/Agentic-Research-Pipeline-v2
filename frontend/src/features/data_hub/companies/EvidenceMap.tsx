import type { CSSProperties } from "react";
import { dateText } from "../../../lib/runs";
import { BAR, cellOf, CELLS, reportOf, segmentsOf, shareOf, shareText, type Cell } from "./involvementMap";
import type { ActivityVerdict, Overview, Rules } from "./involvement";
import { VerdictText } from "./VerdictText";

const SIGNS: Partial<Record<Cell, string>> = { sold: "sold", possible: "?" };

function Confirmed({ activity: { confirmed, changed_since_confirmed: changed } }: { activity: ActivityVerdict }) {
  if (!confirmed) return null;
  return changed ? <span className="inv-changed">Changed since confirmed</span> : <span className="muted">{confirmed.confirmed_by}, {dateText(confirmed.confirmed_at)}</span>;
}

type Props = { overview: Overview; rules: Rules | undefined; rows: ActivityVerdict[]; open: string | null; onOpen: (activity: ActivityVerdict) => void };

/** Which business segment could contain which activity (spec involvement-evidence-map): a row per activity, a column per segment. */
export function EvidenceMap({ overview: o, rules, rows, open, onOpen }: Props) {
  const segments = segmentsOf(o);
  const kinds = new Set(o.activities.flatMap((a) => segments.map((s) => cellOf(o, a, s, rules))));
  return (
    <>
      <div className="scroll-box inv-frame">
        <table className="inv-map" aria-label="Controversial activities" style={{ "--segments": segments.length } as CSSProperties}>
          <thead>
            <tr>
              <th scope="col" className="inv-name">Activity</th>
              {segments.map((s) => {
                const share = shareOf(s, o.group_revenue);
                return (
                  <th key={s.id} scope="col" title={s.segment ?? undefined}>
                    <span className="inv-share" aria-hidden="true">{share !== null && <i style={{ height: `${Math.min(Math.max(share, 0), 100)}%` }} />}</span>
                    <span className="inv-segment">{s.segment ?? "Without a name"}</span> <span className="inv-pct">{share === null ? "–" : shareText(share)}</span>
                  </th>
                );
              })}
              <th scope="col" className="inv-report">In the report</th>
              <th scope="col" className="inv-proposal">Proposal</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => {
              const report = reportOf(a);
              return (
                <tr key={a.activity} aria-current={a.activity === open || undefined} onClick={() => onOpen(a)}>
                  <th scope="row" className="inv-name"><button type="button" className="row-pick">{a.name}</button></th>
                  {segments.map((s) => {
                    const kind = cellOf(o, a, s, rules);
                    return <td key={s.id}><span className="inv-cell" data-cell={kind} title={`${s.segment ?? "Segment"}: ${CELLS[kind]}`}><span className="inv-sign" aria-hidden="true">{SIGNS[kind]}</span><span className="visually-hidden">{CELLS[kind]}</span></span></td>;
                  })}
                  <td className="inv-report" data-sign={report.sign}>{report.text}</td>
                  <td className="inv-proposal"><VerdictText verdict={a.verdict} /><Confirmed activity={a} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="inv-key">
        {(Object.keys(CELLS) as Cell[]).filter((k) => kinds.has(k)).map((k) => <span key={k}><span className="inv-cell" data-cell={k} aria-hidden="true" />{CELLS[k][0].toUpperCase() + CELLS[k].slice(1)}</span>)}
        {/* only on a phone, where the squares stand without their words */}
        {BAR.filter(([v]) => o.activities.some((a) => a.verdict === v)).map(([v]) => <span key={v} className="inv-square"><VerdictText verdict={v} /></span>)}
      </p>
    </>
  );
}
