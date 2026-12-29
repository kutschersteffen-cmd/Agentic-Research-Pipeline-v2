import { useState, type ReactNode } from "react";
import { LoadError } from "../../../components/LoadError";
import { Failure, ListWindow, Loading, Note, useRights } from "../../../pages/theme-builder/parts";
import { compareYears, useRiskAction, useWork, useYears, type Years } from "./api";
import { signed, type Risks } from "./model";
import { Drawing, Pick, Report, Seg, button, companyHref, riskHref, tip } from "./parts";

type Row = { i: number; name: string; counts: number[]; change: number };
const REPORTS = ["Two years before", "One year before", "Newest report"];

export function OverYears({ risks, views }: { risks: Risks; views: ReactNode }) {
  const { data: years, isPending, error, isError } = useYears();
  const work = useWork().data;
  const running = work?.years_run?.state === "running";
  return (
    <>
      {running && <Note><span className="rs-wheel" aria-hidden="true" /><strong>Reading the older reports</strong><br />ARP loads them from the SEC one after the other. A sector takes some minutes. {work.years_run?.step.includes(" of ") && `Done: ${work.years_run.step} companies.`}</Note>}
      {work?.years_run?.state === "failed" && <Note tone="bad"><strong>The comparison stopped</strong><br />{work.years_run.error}</Note>}
      {isPending ? <Loading /> : isError ? <LoadError what="The comparison" error={error} /> : years ? <Compared risks={risks} years={years} views={views} />
        : <><div className="cr-controls">{views}</div>{!running && <p>No sector has been read over the years yet.</p>}</>}
      {work && !running && <Read risks={risks} done={years?.sector} />}
    </>
  );
}

/** Reading the older reports of a sector. */
function Read({ risks, done }: { risks: Risks; done?: string }) {
  const { canEdit } = useRights();
  const [sector, setSector] = useState(done ?? risks.sectors[0] ?? "");
  const start = useRiskAction(compareYears);
  if (!canEdit) return null;
  return (
    <section className="tb-section">
      <h2>{done ? "Read another sector" : "Read a sector over three years"}</h2>
      <p className="muted">ARP loads the two annual reports before the newest one from the SEC. That costs nothing.{done && ` It replaces ${done}.`}</p>
      <div className="tb-actions">
        <Pick label="Sector" options={risks.sectors.map((s) => [s, s])} value={sector} onChange={setSector} />
        <button type="button" disabled={start.isPending} aria-busy={start.isPending} onClick={() => start.mutate(sector)}>Read the older reports</button>
      </div>
      <Failure of={start.error} />
    </section>
  );
}

function Compared({ risks, years, views }: { risks: Risks; years: Years; views: ReactNode }) {
  const rows: Row[] = risks.categories.flatMap((c, i) => { const trend = years.risks[c.key]; return trend ? [{ i, name: c.name, counts: trend.counts, change: trend.counts.at(-1)! - trend.counts[0] }] : []; });
  const largest = [...rows].sort((a, b) => Math.abs(b.change) - Math.abs(a.change));
  const [view, setView] = useState<"lines" | "table">("lines");
  const [key, setKey] = useState(() => (largest[0] ? risks.categories[largest[0].i].key : ""));
  const picked = rows.find((r) => risks.categories[r.i].key === key) ?? largest[0];
  if (!picked) return <p>No company of this sector has three reports that can be compared.</p>;
  const pickedKey = risks.categories[picked.i].key, trend = years.risks[pickedKey];
  const onPick = (row: Row) => setKey(risks.categories[row.i].key);
  return (
    <>
      <div className="cr-controls">
        {views}
        <Seg label="Chart" options={[["lines", "Lines"], ["table", "Table"]]} value={view} onChange={setView} />
        <Pick label="Risk" options={rows.map((r) => [risks.categories[r.i].key, r.name])} value={pickedKey} onChange={setKey} />
      </div>
      <p className="muted">{years.sector}, {years.companies} companies.</p>
      {view === "lines" ? <Lines rows={rows} named={largest.slice(0, 6)} picked={picked} of={years.companies} onPick={onPick} /> : <Counts rows={rows} onPick={onPick} />}
      <div className="tb-section-head"><h2>{picked.name}</h2><a className="button-link" href={riskHref(pickedKey)}>Open this risk</a></div>
      <div className="cr-halves"><Moved title="New since two years before" rows={trend.added} /><Moved title="No longer named" rows={trend.dropped} /></div>
      <p className="cr-foot">Companies repeat {years.repeated_pct}% of their risk statements from the year before almost word for word, so a real change stands out. {years.of - years.companies} of {years.of} companies are left out, because one of the three reports is missing or could not be cut into statements in the same way. A few entries will be in the wrong category; the quotes let you check them.</p>
    </>
  );
}

const W = 1040, H = 560, X = [70, 390, 710];

function Lines({ rows, named, picked, of, onPick }: { rows: Row[]; named: Row[]; picked: Row; of: number; onPick: (row: Row) => void }) {
  const top = Math.max(0.2, Math.ceil(Math.max(...rows.flatMap((r) => r.counts)) / of * 5) / 5);
  const y = (count: number) => H - 34 - (count / of / top) * (H - 60);
  const big = new Set([...named, picked]);
  const labels = [...big].map((row) => ({ row, y: y(row.counts.at(-1)!) })).sort((a, b) => a.y - b.y);
  labels.forEach((l, i) => { if (i) l.y = Math.max(l.y, labels[i - 1].y + 17); });
  const over = Math.max(0, labels.at(-1)!.y - (H - 24));
  labels.forEach((l) => { l.y -= over; });
  const order = [...rows].sort((a, b) => Number(big.has(a)) - Number(big.has(b)) || Number(a === picked) - Number(b === picked));
  return (
    <>
      <Drawing width={W} height={H} min={820} label="Risks over three reports">
        {Array.from({ length: Math.round(top * 5) + 1 }, (_, k) => k / 5).map((v) => <g key={v}><line className="cr-grid" x1={X[0]} x2={X[2]} y1={y(v * of)} y2={y(v * of)} /><text className="cr-small" x={X[0] - 12} y={y(v * of) + 4} textAnchor="end">{Math.round(v * 100)}%</text></g>)}
        {REPORTS.map((name, i) => <text key={name} className="cr-small" x={X[i]} y={H - 8} textAnchor="middle">{name}</text>)}
        {order.map((row) => {
          const points = row.counts.map((c, i) => `${X[i]},${y(c)}`).join(" ");
          return (
            <g key={row.i} className={row === picked ? "cr-year on" : big.has(row) ? "cr-year big" : "cr-year"} {...button(`${row.name}: ${row.counts.join(", ")} companies`, () => onPick(row), row === picked)} {...tip(`${signed(row.change)} companies`, row.name, `${row.counts.join(", ")} of ${of}`)}>
              <polyline className="hit" points={points} /><polyline points={points} />{row.counts.map((c, i) => <circle key={i} cx={X[i]} cy={y(c)} r="4" />)}
            </g>
          );
        })}
        {labels.map(({ row, y: at }) => <g key={row.i}><line className="cr-grid" x1={X[2] + 6} x2={X[2] + 22} y1={y(row.counts.at(-1)!)} y2={at} /><text className={row === picked ? "cr-label on" : "cr-label"} x={X[2] + 27} y={at + 4}>{row.name} {signed(row.change)}</text></g>)}
      </Drawing>
      <p className="muted">Named are the six largest changes and the risk you picked. Click a line.</p>
    </>
  );
}

const Counts = ({ rows, onPick }: { rows: Row[]; onPick: (row: Row) => void }) => (
  <ListWindow rows={[...rows].sort((a, b) => b.change - a.change)} name={(r) => r.name} find="Find a risk">{(shown) => (
    <table className="tb-table" aria-label="Risks over three reports">
      <thead><tr><th>Risk</th>{REPORTS.map((name) => <th key={name} className="tb-number">{name}</th>)}<th className="tb-number">Change</th></tr></thead>
      <tbody>{shown.map((r) => <tr key={r.i}><td><button type="button" className="link-button" onClick={() => onPick(r)}>{r.name}</button></td>{r.counts.map((c, i) => <td key={i} className="tb-number">{c}</td>)}<td className="tb-number">{signed(r.change)}</td></tr>)}</tbody>
    </table>
  )}</ListWindow>
);

const Moved = ({ title, rows }: { title: string; rows: Years["risks"][string]["added"] }) => (
  <section>
    <h3>{title}: {rows.length}</h3>
    {rows.length ? <div className="cr-window cr-low" tabIndex={0} role="region" aria-label={title}><ul className="cr-quotes">{rows.map((m) => <li key={m.company_id}><a href={companyHref(m.company_id)}>{m.name}</a><p>{m.heading} <Report url={m.url} quote={m.heading} /></p></li>)}</ul></div> : <p className="muted">None.</p>}
  </section>
);
