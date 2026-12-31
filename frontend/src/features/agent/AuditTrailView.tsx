import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Icon } from "../../components/Icon";
import { Menu, MenuItem } from "../../components/ui/Menu";
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";
import { API_BASE, downloadFile } from "../../api/client";
import { apiMessage } from "../../lib/apiError";
import { markPressed } from "../../lib/pressedButton";
import { figureNumber } from "./answer";
import { GAP } from "../../lib/gap";

type View = components["schemas"]["AuditView"];
type Step = components["schemas"]["AuditStep"];
type Table = components["schemas"]["AuditTable"];
type Again = components["schemas"]["RepeatedTrail"];

const FILES = [["xlsx", "Excel, with formulas"], ["docx", "Word"], ["pdf", "PDF"], ["md", "Markdown"], ["txt", "Text"], ["json", "JSON"]] as const;
const BY: Record<Step["by"], string> = {
  person: "Person", rule: "Fixed rule, no language model", model: "Language model", database: "Stored data and fixed arithmetic", sandbox: "Program code in the sandbox",
};
const SHOWN_ROWS = 200;

const path = (turn_id: string) => ({ params: { path: { turn_id } } });
const trailOf = (turn: string) => typedApi.GET("/api/agent/turns/{turn_id}/audit", path(turn)).then((r) => unwrap(r) as View);
const repeatOf = (turn: string) => typedApi.POST("/api/agent/turns/{turn_id}/audit/repeat", path(turn)).then((r) => unwrap(r) as Again);

const time = (at: string) => new Date(at).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
const number = (n: number | null | undefined) => (n == null ? "" : figureNumber(n));
const cell = (v: unknown) => (typeof v === "number" ? (Number.isInteger(v) ? String(v) : figureNumber(v)) : v == null ? "" : String(v));

/** Rows in a window of fixed height, so that a long table never makes the page endless. */
function Rows({ label, columns, rows }: { label: string; columns: string[]; rows: unknown[][] }) {
  const right = columns.map((_, i) => rows.length > 0 && rows.every((r) => r[i] == null || typeof r[i] === "number"));
  return (
    <div className="ag-audit-rows" role="region" aria-label={label} tabIndex={0}>
      <table className="ag-table">
        <thead><tr>{columns.map((c, i) => <th key={i} scope="col" className={right[i] ? "ag-num" : undefined}>{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={right[j] ? "ag-num" : undefined}>{cell(v)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

const verdict = (agrees: boolean | null | undefined) => (agrees == null ? "Not checked" : agrees ? "Yes" : "No");

function Values({ table: t }: { table: Table }) {
  const wrong = [...t.figures ?? [], ...t.formulas ?? []].filter((f) => f.agrees === false).length;
  return (
    <>
      {(t.figures ?? []).length > 0 && (
        <Rows label="Figures calculated again" columns={["Figure", "Shown", "Calculated again", "How", "Agrees"]}
          rows={t.figures!.map((f) => [f.label, number(f.shown), number(f.again), f.how, verdict(f.agrees)])} />
      )}
      {wrong > 0 && <p className="error-text">{wrong === 1 ? "1 figure does" : `${wrong} figures do`} not agree with the values below. Check before you use the answer.</p>}
      {t.rows.length > 0 && <><h4>{t.title}</h4><Rows label={t.title} columns={t.columns} rows={t.rows.slice(0, SHOWN_ROWS)} /></>}
      {t.total_rows > SHOWN_ROWS && <p className="ag-lead">The first {SHOWN_ROWS} of {t.total_rows} rows. The Excel file has all.</p>}
    </>
  );
}

function StepItem({ step: s, again }: { step: Step; again?: Again["steps"][number] }) {
  return (
    <li>
      <h3>{s.title}{s.status === "failed" && <span className="error-text"> (failed)</span>}</h3>
      <p className="ag-lead">{[BY[s.by ?? "rule"], s.at && time(s.at), s.seconds != null && `${s.seconds} s`].filter(Boolean).join(GAP)}</p>
      {s.text && <p>{s.text}</p>}
      {(s.inputs ?? []).length > 0 && <dl className="ag-audit-facts">{s.inputs!.map((e, i) => <div key={i}><dt>{e.label}</dt><dd>{e.value}</dd></div>)}</dl>}
      {s.code && <pre className="mono ag-code" aria-label="The code of this step" tabIndex={0}>{s.code}</pre>}
      {(s.tables ?? []).map((t, i) => <Values key={i} table={t} />)}
      {(s.notes ?? []).map((n, i) => <p key={i} className="ag-lead">{n}</p>)}
      {again && <RunAgain again={again} />}
    </li>
  );
}

/** What this read gives today, beside what it gave for the answer. */
function RunAgain({ again }: { again: Again["steps"][number] }) {
  if (again.error) return <p className="error-text" role="status">Run again today: {again.error}</p>;
  if (again.same) return <p role="status"><b>Run again today: the same result.</b></p>;
  return (
    <div role="status">
      <p><b>Run again today: the data has changed.</b> {again.rows_then === again.rows_now ? `Still ${again.rows_now} rows.` : `${again.rows_then} rows then, ${again.rows_now} now.`}</p>
      {(again.changed ?? []).length > 0 && <Rows label="Figures that changed" columns={["Figure", "In the answer", "Today"]} rows={again.changed!.map((c) => [c.label, number(c.then), number(c.now)])} />}
    </div>
  );
}

function Download({ turn }: { turn: string }) {
  const [state, setState] = useState<{ busy?: boolean; error?: string }>({});
  const box = useRef<HTMLSpanElement>(null);
  async function save(fmt: string) {
    markPressed(box.current!.querySelector("button")!);
    setState({ busy: true });
    try {
      await downloadFile(`${API_BASE}/api/agent/turns/${encodeURIComponent(turn)}/audit/${fmt}`, `arp-audit-trail.${fmt}`);
      setState({});
    } catch (e) {
      setState({ error: apiMessage(e) });
    }
  }
  return (
    <span className="ag-export" ref={box}>
      <Menu className="secondary ag-btn" label={<><Icon name="Download" />Export</>} align="right" busy={state.busy}>
        {FILES.map(([fmt, label]) => <MenuItem key={fmt} onClick={() => void save(fmt)}>{label}</MenuItem>)}
      </Menu>
      {state.error && <span className="ag-export-error error-text" role="alert">{state.error}</span>}
    </span>
  );
}

/** Everything ARP did for one answer, in order: who worked, with which inputs, on which values, and where each number of the text stands. */
export function AuditTrailView({ turn, onBack }: { turn: string; onBack: () => void }) {
  const { data, error } = useQuery({ queryKey: ["agent", "audit", turn], queryFn: () => trailOf(turn) });
  const again = useMutation({ mutationFn: () => repeatOf(turn) });
  const trail = data?.trail;
  return (
    <article className="ag-audit">
      <div className="ag-audit-head">
        <button type="button" className="secondary ag-btn" autoFocus onClick={onBack}><Icon name="Back" />Back to the answer</button>
        {trail?.steps.some((s) => s.call) && <button type="button" className="secondary ag-btn" disabled={again.isPending} onClick={() => again.mutate()}><Icon name="Refresh" />{again.isPending ? "Running…" : "Run again on today’s data"}</button>}
        {trail && <Download turn={turn} />}
      </div>
      {error && <p className="error-text" role="alert">{apiMessage(error)}</p>}
      {again.error && <p className="error-text" role="alert">{apiMessage(again.error)}</p>}
      {!data && !error && <p className="ag-lead loading" role="status">Loading the audit trail…</p>}
      {data && trail && (
        <>
          <h2>{trail.question}</h2>
          <p className="ag-lead">Asked by {trail.asked_by}, {time(trail.asked_at)}</p>
          {data.unchanged === true && <p>Record {trail.number}. Unchanged since it was stored.</p>}
          {data.unchanged === false && <p className="error-text" role="alert">Record {trail.number} was changed after it was stored. Do not rely on it.</p>}
          {data.missing && <p className="error-text" role="alert">The audit trail of this answer is missing. ARP stored audit trails at that time, so it was deleted or could not be stored. The values behind its figures are not here.</p>}
          {!trail.complete && !data.missing && <p>This answer is from before ARP stored audit trails. The values behind its figures are not here.</p>}
          {(data.later ?? []).map((e, i) => <p key={i}>{e.label}: {e.value}</p>)}
          <ol className="ag-audit-steps">{trail.steps.map((s, i) => <StepItem key={i} step={s} again={again.data?.steps.find((a) => a.step === i + 1)} />)}</ol>
          {(trail.numbers ?? []).length > 0 && (
            <>
              <h3>Where each number of the answer stands</h3>
              <Rows label="Numbers of the answer" columns={["Number", "Found at", "Sentence"]} rows={trail.numbers!.map((n) => [n.number, n.found ?? "Not matched, please look", n.sentence])} />
            </>
          )}
          <h3>Versions and checksum</h3>
          <dl className="ag-audit-facts">
            {[...trail.versions ?? [], ...(trail.number != null ? [{ label: "Checksum, SHA-256", value: trail.checksum ?? "" }, { label: "Checksum of the record before", value: trail.previous ?? "This is the first record" }] : [])]
              .map((e, i) => <div key={i}><dt>{e.label}</dt><dd>{e.value}</dd></div>)}
          </dl>
        </>
      )}
    </article>
  );
}
