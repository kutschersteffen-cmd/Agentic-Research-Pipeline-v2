import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Failure, Field, Progress, Section, useRights } from "../../theme-builder/parts";
import { useThemeAction, type RunView } from "../../theme-builder/themeApi";
import type { ThemeRef } from "../../theme-builder/address";
import { useConfirm } from "../../../lib/useConfirm";
import { continueValues, startValues, stopValues, useValues } from "../values/valuesApi";
import { againText, missingText, readWith } from "../values/valuesLogic";

/** Asks for a cost limit before the values are read; none is allowed. */
function LimitForm({ label, busy, onStart, onCancel }: { label: string; busy: boolean; onStart: (limit: number | null) => void; onCancel: () => void }) {
  const [text, setText] = useState("");
  const typed = text.trim() === "" ? null : Number(text);
  const ok = typed === null || (Number.isFinite(typed) && typed > 0);
  return (
    <form className="tb-note" aria-label={label} onSubmit={(e) => { e.preventDefault(); if (ok) onStart(typed); }}>
      <Field label="Cost limit in USD"><input type="number" min={0} step="any" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <p className="muted">{typed === null ? "No limit." : `The run stops when the companies it has finished cost ${typed} USD.`}</p>
      <div className="tb-actions">
        <button type="submit" disabled={!ok || busy} aria-busy={busy}>{label}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

/** Under the funnel of the tab Run: how far the values of the schema are read, with Stop and Continue, and after a limit what is left. */
export function ValuesRun({ theme, line, editable }: { theme: ThemeRef; line: NonNullable<RunView["values"]>; editable: boolean }) {
  const { canEdit } = useRights();
  const view = useValues(theme);
  const [asking, setAsking] = useState<"start" | "continue" | null>(null);
  const action = useThemeAction((what: { kind: "start"; limit: number | null; again?: boolean } | { kind: "stop" } | { kind: "continue"; limit?: number | null }) =>
    what.kind === "start" ? startValues(theme, what.limit, what.again) : what.kind === "stop" ? stopValues(theme) : continueValues(theme, what.limit), () => setAsking(null));
  const going = line.state === "running" || line.state === "stopping";
  const atLimit = line.state === "not_started" && view.data?.reason === "limit";
  const missing = view.data?.missing ?? 0;
  const may = canEdit && editable;
  const { ask, dialog } = useConfirm();
  const read = view.data;
  const companies = new Set(read?.rows.map((r) => r.company_id)).size;
  const again = !!read?.profile_changed && may && !going && !asking;
  return (
    <Section title="Values">
      <Failure of={action.error ?? view.error} />
      {line.state === "not_started" ? (
        <p>{atLimit ? `The run reached its limit. ${missingText(missing)}` : "The values are not read yet."}</p>
      ) : (
        <div className="tl-run-line">
          <strong>{line.done ?? 0} of {line.total ?? 0} companies read</strong>
          <span className="muted">{line.state === "stopped" ? "Stopped. What was finished is kept." : line.state === "failed" ? "The reading ended before every company was read." : line.state === "finished" && missing > 0 ? missingText(missing) : ""}</span>
          {line.cost_usd != null && <span className="muted mono tl-run-cost">{line.cost_usd.toFixed(2)} USD</span>}
        </div>
      )}
      {read && readWith(read) && <p className="muted">{readWith(read)}</p>}
      {again && read && (
        <p>The profile has changed since. <button type="button" className="secondary" onClick={() => ask({ title: "Read all again?", text: againText(read), yes: "Read all again", no: "Cancel" }, () => action.mutate({ kind: "start", limit: null, again: true }))}>Read all again</button></p>
      )}
      {!!read?.old_rows && !going && <p className="muted">{read.old_rows.toLocaleString("en-US")} of {companies.toLocaleString("en-US")} companies still have the values from before.</p>}
      {dialog}
      {going && <Progress done={line.done ?? 0} of={line.total ?? 0} label="Companies read" />}
      <div className="tb-actions">
        {going && may && <button type="button" className="secondary" disabled={line.state === "stopping" || action.isPending} aria-busy={action.isPending} onClick={() => action.mutate({ kind: "stop" })}><Icon name="Stop" />Stop</button>}
        {(line.state === "stopped" || line.state === "failed") && may && !asking && (view.data?.reason === "cost"
          ? <button type="button" onClick={() => setAsking("continue")}>Continue</button>
          : <button type="button" disabled={action.isPending} aria-busy={action.isPending} onClick={() => action.mutate({ kind: "continue" })}>Continue</button>)}
        {(line.state === "not_started" || line.state === "finished") && missing > 0 && may && !asking && <button type="button" onClick={() => setAsking("start")}>Read the values</button>}
      </div>
      {asking && <LimitForm label={asking === "start" ? "Read the values" : "Continue"} busy={action.isPending} onStart={(limit) => action.mutate(asking === "start" ? { kind: "start", limit } : { kind: "continue", limit })} onCancel={() => setAsking(null)} />}
    </Section>
  );
}
