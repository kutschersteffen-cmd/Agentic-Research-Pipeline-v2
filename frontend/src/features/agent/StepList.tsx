import type { RowState } from "../../lib/agent";
import type { Source, Step, StepMark } from "./answer";

const DRAW: Record<StepMark, { color: string; label: string; body: React.ReactNode }> = {
  ok: { color: "var(--arp-ink3)", label: "Done", body: <><circle cx="8" cy="8" r="6.5" /><path d="M5.2 8.2l2 2 3.6-4" /></> },
  wait: { color: "var(--arp-amber)", label: "Waiting for you", body: <><circle cx="8" cy="8" r="6.5" /><path d="M8 4.5V8l2.3 1.4" /></> },
  run: { color: "var(--arp-run)", label: "Working", body: null },
  idle: { color: "var(--arp-segEdge)", label: "Not started", body: <circle cx="8" cy="8" r="6.5" /> },
  flag: { color: "var(--arp-red)", label: "Problem", body: <><circle cx="8" cy="8" r="6.5" /><path d="M8 4.6v4M8 11.2v.1" /></> },
};
export const MARK_OF_ROW: Record<RowState, StepMark> = { done: "ok", wait: "wait", run: "run", stopped: "idle", failed: "flag" };

/** The state of a step or a chat: grey done, amber the person's turn, blue ARP at work, red a problem. */
export function Mark({ mark }: { mark: StepMark }) {
  const d = DRAW[mark];
  if (mark === "run") return <span className="ag-mark ag-mark-run loading" role="img" aria-label={d.label} />;
  return (
    <svg className={`ag-mark ag-mark-${mark}`} viewBox="0 0 16 16" width="14" height="14" fill="none" stroke={d.color} strokeWidth="1.5" strokeLinecap="round" role="img" aria-label={d.label}>
      {d.body}
    </svg>
  );
}

export function StepList({ steps }: { steps: Step[] }) {
  return (
    <ol className="ag-steps">
      {steps.map((s, i) => (
        <li key={i}>
          <Mark mark={s.mark} />
          <span>{s.text}</span>
          {s.seconds != null && <span className="mono ag-secs">{s.seconds < 1 ? "<1 s" : `${Math.round(s.seconds)} s`}</span>}
          {s.detail && <small>{s.detail}</small>}
        </li>
      ))}
    </ol>
  );
}

const SOURCES_OF_ARP: Step[] = [
  { mark: "ok", text: "Portfolios", detail: "Holdings with their date" },
  { mark: "ok", text: "Documents", detail: "Reports and filings" },
  { mark: "ok", text: "Company data", detail: "Reviewed values with their page" },
  { mark: "ok", text: "Votes and engagements", detail: "StewardIQ" },
  { mark: "ok", text: "Themes", detail: "Theme Lab" },
];

/** The Steps pane of a chat without a question. */
export function NoSteps() {
  return (
    <>
      <p className="ag-lead">ARP reads these when it answers. The steps and sources of an answer show up here.</p>
      <StepList steps={SOURCES_OF_ARP} />
    </>
  );
}

/** The sources of an answer, numbered as in its text; the picked one with the passage it cites and a button that opens it. */
export function SourceList({ sources, picked, onPick, onOpen }: { sources: Source[]; picked: number; onPick: (i: number) => void; onOpen: (s: Source) => void }) {
  if (sources.length === 0) return <p className="ag-lead">No sources yet. They appear with the answer.</p>;
  const s = sources[Math.min(picked, sources.length - 1)];
  return (
    <>
      <div className="ag-sources">
        {sources.map((x, i) => (
          <button key={x.key} type="button" aria-pressed={x === s} onClick={() => onPick(i)}>
            <span className="mono">{i + 1}</span>
            <b>{x.title}</b>
            <small>{x.detail}</small>
          </button>
        ))}
      </div>
      {s.text && <p className="ag-notes">{s.text.trim()}</p>}
      {s.quote && <blockquote className="ag-paper"><mark>{s.quote.replace(/\s*\|\s*/g, " ").trim()}</mark></blockquote>}
      {(s.rawUrl || (s.rows ?? []).length > 0) && (
        <button type="button" className="secondary ag-btn" onClick={() => onOpen(s)}>{s.rawUrl ? "Open the document" : "Open the source"}</button>
      )}
    </>
  );
}
