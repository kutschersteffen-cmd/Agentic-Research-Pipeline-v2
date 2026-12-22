import type { StatsRow } from "./votingStats";

export const n = (v: number) => v.toLocaleString("en-US");

/** The table of a `/votes/stats` query; with a second group (`title2`) each row also names it. */
export function StatsTable({ title, title2, rows, onPick }: { title: string; title2?: string; rows: StatsRow[]; onPick?: (key: string) => void }) {
  return (
    <div className="pb-table-wrap">
      <table className="pb-table pb-vs-table">
        <thead>
          <tr><th>{title}</th>{title2 && <th>{title2}</th>}<th>Meetings</th><th>Items</th><th>Voted</th><th>Against management</th><th>Against %</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.key}\u0000${r.key2 ?? ""}`}>
              <td>{onPick ? <button type="button" className="secondary" onClick={() => onPick(r.key)}>{r.key}</button> : r.key}</td>
              {title2 && <td>{r.key2}</td>}
              <td>{n(r.meetings)}</td><td>{n(r.items)}</td><td>{n(r.voted)}</td><td>{n(r.against_management)}</td>
              <td><span className="pb-pct"><span className="pb-pct-fill" style={{ width: `${Math.min(r.against_pct, 100)}%` }} />{r.against_pct}</span></td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={title2 ? 7 : 6} className="muted">Nothing to show.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
