import { OriginalLink } from "../../../components/OriginalPage";
import { useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { StepTabs } from "../../../components/StepTabs";
import { dateText } from "../../../lib/runs";
import { Failure, Note, Pill, count, usePick, useRights } from "../../../pages/theme-builder/parts";
import { readReports, useFolderAction } from "./api";
import type { FolderView, WatchColumn, WatchItem, WatchReading, WatchView } from "./contents";
import { DetailPanel } from "./DetailPanel";
import { DecideWindow, LimitsWindow } from "./WatchWindows";
import { folderHref, num, pct } from "./words";

const STATE = { holds: ["Holds", "good"], early: ["Early sign", undefined], against: ["Against", "warn"], silent: ["Not stated", undefined] } as const;
const CHOICE = { change: "Assumptions opened again", keep: "Thesis kept", end: "Watch ended" };
const quarter = (report: { form: string; period_end: string | null; filed_at: string }) => `${report.form} to ${dateText(report.period_end ?? report.filed_at)}`;
/** The number the limits are held against, or the model's words where there is none. */
function short(item: WatchItem, { value, summary, numbers = [] }: WatchReading) {
  if (value == null) return summary;
  if (item.kind === "tax_rate") return `${num(value, { digits: 1 })} %`;
  if (item.kind === "growth") return pct(value);
  const amount = (role: string) => numbers.find((n) => n.role === role)?.value ?? 0;
  return `${num(amount("debt") - amount("cash"), { digits: 1 })} USD m (${pct(value)})`;
}

/** The finished folder against every report its companies filed since (spec thesis-watch). */
export function WatchStep({ folder }: { folder: FolderView }) {
  const { watch } = folder;
  const { mayApprove } = useRights();
  const [asked, setAsked] = useState<"decide" | "limits" | null>(null);
  const [open, setOpen] = useState(0);
  const { picked, pick, close } = usePick<string>();
  const companies = [...new Set(watch?.items.map((i) => i.company))];
  const items = watch?.items.filter((i) => i.company === companies[open]) ?? [];
  const reports = watch?.reports.filter((r) => r.company === companies[open]) ?? [];
  const mayAct = mayApprove(null) && !!watch && !["running", "outdated", "ended"].includes(folder.watch_phase ?? "");
  const report = reports.find((r) => items.some((i) => picked === `${r.accession}/${i.id}`)), item = items.find((i) => picked === `${report?.accession}/${i.id}`);
  return (
    <>
      <WatchNote folder={folder} onDecide={() => setAsked("decide")} />
      <div className="tb-section-head rs-step-head">
        <h2>Watch</h2>
        {mayAct && <div className="tb-actions rs-watch-tools">
          <button type="button" className="secondary" onClick={() => setAsked("limits")}>Limits</button>
          {folder.watch_phase !== "decide" && watch.reports.length > 0 && <button type="button" className="secondary" onClick={() => setAsked("decide")}>Decide</button>}
        </div>}
      </div>
      <p className="tb-intro">ARP holds the assumptions of this research against each new quarterly and annual report. The model finds the passages and says which column is the newer one; code checks that each number and its scale stand in the report and compares it with the limits.</p>
      {companies.length > 1 && <StepTabs label="Companies" tabs={companies.map((c, i) => ({ id: String(i), label: c }))} active={String(open)} onSelect={(id) => { close(); setOpen(Number(id)); }} />}
      {reports.length > 0 && <WatchTable items={items} reports={reports} picked={picked} onPick={pick} />}
      {watch && reports.length === 0 && folder.watch_phase !== "running" && <p className="muted">No report of {companies[open]} has been read yet.</p>}
      {watch && watch.not_watched.length > 0 && <ul className="rs-list">{watch.not_watched.map((why) => <li key={why}>Not watched: {why}</li>)}</ul>}
      {watch && <Decisions watch={watch} />}
      {report && item && <DetailPanel title={quarter(report)} onClose={close}><CellDetail item={item} report={report} /></DetailPanel>}
      {asked === "decide" && <DecideWindow folder={folder} onClose={() => setAsked(null)} />}
      {asked === "limits" && watch && <LimitsWindow folder={folder} items={watch.items} onClose={() => setAsked(null)} />}
    </>
  );
}

/** Where the watch stands and the one thing to do about it. */
function WatchNote({ folder, onDecide }: { folder: FolderView; onDecide: () => void }) {
  const { canEdit, mayApprove } = useRights();
  const read = useFolderAction(folder.folder_id, () => readReports(folder.folder_id));
  const { watch, watch_phase: phase } = folder;
  const unread = watch?.unread ?? [];
  const start = (label: string) => canEdit && <button type="button" disabled={read.isPending} aria-busy={read.isPending} onClick={() => read.mutate(undefined)}><Icon name="Start" />{label}</button>;
  const note = (tone: "good" | "warn" | "bad" | "run" | undefined, title: ReactNode, text: ReactNode, action?: ReactNode) => <><Note tone={tone} action={action || undefined}><strong>{title}</strong><p>{text}</p></Note><Failure of={read.error} /></>;
  const cost = "Each report takes one call to the language model.";

  if (phase === "running") return note("run", <><span className="rs-wheel" aria-hidden="true" />The agent reads the new reports</>, "You can leave this page; the work goes on in the background.");
  if (folder.next_step !== null) return note(undefined, watch ? "The assumptions are open again" : "Not started", watch ? "The watch starts anew when the new report is approved. Decisions stay." : "The watch starts when the research is finished and its report approved.", watch && <a className="button-link secondary" href={folderHref(folder.folder_id)}>Open the next step</a>);
  if (phase === null || phase === "outdated") return note(undefined, "Hold this research against new reports", `ARP looks for the reports its companies filed since, and reads them. ${cost}`, start("Start watch"));
  if (phase === "ended") return note(undefined, "The watch has ended", "New reports are no longer looked for.", start("Watch again"));
  if (phase === "decide") return note("warn", "The newest report speaks against the thesis", mayApprove(null) ? "Decide what happens with it." : "An approver decides what happens with it.", mayApprove(null) && <button type="button" onClick={onDecide}>Decide</button>);
  if (phase === "failed") return note("bad", "The reading stopped", watch?.run?.message, start("Try again"));
  if (phase === "unread") return note("warn", unread.length === 1 ? "A new report is there" : `${unread.length} new reports are there`, `${unread.map((r) => `${r.company}, ${quarter(r)}`).join("; ")}. ${cost}`, start(unread.length === 1 ? "Read it" : "Read them"));
  return note("good", watch?.reports.length ? "Nothing to decide" : "No new report yet", "ARP looks for new reports once a day and tells you when there is one.", start("Look now"));
}

function WatchTable({ items, reports, picked, onPick }: { items: WatchItem[]; reports: WatchColumn[]; picked: string | null; onPick: (cell: string) => void }) {
  const left = reports.flatMap((r) => r.left_out.map((why) => `${quarter(r)}: ${why}`));
  return (
    <>
      <div className="tb-table-wrap rs-watch-wrap">
        <table className="tb-table rs-watch" aria-label="Assumptions and reports">
          <thead><tr><th>Assumption</th>{[...reports].reverse().map((r) => <th key={r.accession}><a href={r.url} target="_blank" rel="noreferrer">{quarter(r)}</a><small className="rs-under">Filed {dateText(r.filed_at)}</small></th>)}</tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <td>{item.name}<small className="rs-under">Assumed: {item.assumed}</small></td>
                {[...reports].reverse().map((r) => {
                  const cell = r.cells[item.id], key = `${r.accession}/${item.id}`;
                  if (!cell) return <td key={key} className="muted">Not read</td>;
                  const [word, tone] = STATE[cell.state];
                  return <td key={key}><button type="button" className="rs-cell" aria-pressed={picked === key} aria-label={`${item.name}, ${quarter(r)}: ${word}`} onClick={() => onPick(key)}><Pill tone={tone}>{word}</Pill><small className="rs-under">{short(item, cell.reading)}</small></button></td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {left.length > 0 && <details className="rs-more"><summary>Left out: {left.length}</summary><ul className="rs-list">{left.map((why) => <li key={why}>{why}</li>)}</ul></details>}
    </>
  );
}

function CellDetail({ item, report }: { item: WatchItem; report: WatchColumn }) {
  const cell = report.cells[item.id];
  if (!cell) return <p>The agent gave no usable reading.</p>;
  const { reading, state } = cell;
  const [word, tone] = STATE[state];
  return (
    <>
      <p><Pill tone={tone}>{word}</Pill></p>
      <h3>{item.name}</h3>
      {reading.value != null && <p>{short(item, reading)}. Allowed is {num(item.low!)} to {num(item.high!)} %{item.kind === "net_debt" && " of difference"}.</p>}
      {reading.why && <p>{reading.why}</p>}
      {reading.quote && <><h3>From the report</h3><blockquote className="rs-paper">{reading.quote}</blockquote></>}
      {!!reading.numbers?.length && <dl className="tb-facts">{reading.numbers.map((n) => <div key={n.role} className="rs-amount-row"><dt>{n.label}</dt><dd>{num(n.value, { digits: 1 })}{n.role === "rate" ? " %" : " USD m"}</dd></div>)}</dl>}
      <p><OriginalLink title={`${report.form} of ${dateText(report.filed_at)}`} src={report.url} quote={reading.quote}>Open the {report.form} of {dateText(report.filed_at)}</OriginalLink></p>
    </>
  );
}

function Decisions({ watch }: { watch: WatchView }) {
  if (watch.decisions.length === 0) return null;
  return (
    <section className="tb-section">
      <h3>{count(watch.decisions.length, "decision", "decisions")}</h3>
      <ul className="rs-list rs-decisions">{watch.decisions.map((d) => <li key={d.at}>{CHOICE[d.choice]}: {d.reason}<small className="rs-under">{d.by}, {dateText(d.at)}</small></li>)}</ul>
    </section>
  );
}

