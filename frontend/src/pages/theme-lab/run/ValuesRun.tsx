import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Failure, Field, Progress, Section, useRights } from "../../theme-builder/parts";
import { useThemeAction, type RunView } from "../../theme-builder/themeApi";
import type { ThemeRef } from "../../theme-builder/address";
import { useThemeProfile } from "../profile-window/profileApi";
import { continueValues, startValues, stopValues, useValues } from "../values/valuesApi";
import { ReadWith } from "../values/ReadWith";
import { missingText } from "../values/valuesLogic";

/** Asks for a cost limit before the values are read; none is allowed. It starts with `first`, the limit of the profile. */
function LimitForm({ label, first, busy, onStart, onCancel }: { label: string; first?: number; busy: boolean; onStart: (limit: number | null) => void; onCancel: () => void }) {
  const [entered, setText] = useState<string | null>(null);
  const text = entered ?? String(first ?? "");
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
  const limit = useThemeProfile(theme).data?.settings.cost_limit_usd;
  const [asking, setAsking] = useState<"start" | "continue" | null>(null);
  const action = useThemeAction((what: { kind: "start"; limit: number | null; again?: boolean } | { kind: "stop" } | { kind: "continue"; limit?: number | null }) =>
    what.kind === "start" ? startValues(theme, what.limit, what.again) : what.kind === "stop" ? stopValues(theme) : continueValues(theme, what.limit), () => setAsking(null));
  const going = line.state === "running" || line.state === "stopping";
  const atLimit = line.state === "not_started" && view.data?.reason === "limit";
  const missing = view.data?.missing ?? 0;
  const may = canEdit && editable;
  const read = view.data;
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
      {read && <ReadWith theme={theme} view={read} may={may && !asking} going={going} />}
      {going && <Progress done={line.done ?? 0} of={line.total ?? 0} label="Companies read" />}
      <div className="tb-actions">
        {going && may && <button type="button" className="secondary" disabled={line.state === "stopping" || action.isPending} aria-busy={action.isPending} onClick={() => action.mutate({ kind: "stop" })}><Icon name="Stop" />Stop</button>}
        {(line.state === "stopped" || line.state === "failed") && may && !asking && (view.data?.reason === "cost"
          ? <button type="button" onClick={() => setAsking("continue")}>Continue</button>
          : <button type="button" disabled={action.isPending} aria-busy={action.isPending} onClick={() => action.mutate({ kind: "continue" })}>Continue</button>)}
        {(line.state === "not_started" || line.state === "finished") && missing > 0 && may && !asking && <button type="button" onClick={() => setAsking("start")}>Read the values</button>}
      </div>
      {asking && <LimitForm label={asking === "start" ? "Read the values" : "Continue"} first={asking === "start" ? limit : undefined} busy={action.isPending} onStart={(limit) => action.mutate(asking === "start" ? { kind: "start", limit } : { kind: "continue", limit })} onCancel={() => setAsking(null)} />}
    </Section>
  );
}
