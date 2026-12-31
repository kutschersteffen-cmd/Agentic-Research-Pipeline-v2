import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Failure, Field, SidePanel } from "../../theme-builder/parts";
import { SourceQuote } from "../../theme-builder/RatingEvidence";
import { refOf, useThemeAction, type ThemeState } from "../../theme-builder/themeApi";
import { valueText } from "./kinds";
import { decideValue, type ValueField, type ValueRow, type ValueVerdict } from "./valuesApi";

const NUMERIC = new Set(["number", "currency_amount", "percentage"]);
const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const DECISIONS = { approved: "Approved", corrected: "Corrected", rejected: "Rejected" } as const;

/** One value of one company: the quote with its source, why it is doubtful, who decided it, and, while the list is not submitted, Correct and Reject. */
export function ValuePanel({ theme, row, field, editable, onClose }: { theme: ThemeState; row: ValueRow; field: ValueField; editable: boolean; onClose: () => void }) {
  const [correcting, setCorrecting] = useState(false);
  const [typed, setTyped] = useState("");
  const decide = useThemeAction((v: ValueVerdict) => decideValue(refOf(theme), row, v), () => setCorrecting(false));
  const shown = valueText(row);
  const { decision } = row;
  const stated = row.status === "clear" || row.status === "doubtful";
  const typedValue = (): string | number | boolean => (field.type === "boolean" ? typed === "yes" : NUMERIC.has(field.type) ? Number(typed) : typed.trim());
  const ready = field.type === "boolean" ? typed !== "" : NUMERIC.has(field.type) ? typed.trim() !== "" && Number.isFinite(Number(typed)) : typed.trim() !== "";
  return (
    <SidePanel title={`${row.name}: ${field.name}`} onClose={onClose}>
      <h3>{shown ?? (row.status === "error" ? "Not read" : "Not stated")}</h3>
      {row.period && <p>Period: {row.period}</p>}
      {row.confidence !== null && <p>Confidence {Math.round(row.confidence * 100)} %</p>}
      {row.reasons.length > 0 && <><h4>Why it is doubtful</h4><ul className="tl-open">{row.reasons.map((r) => <li key={r}>{r}</li>)}</ul></>}
      {row.quote && row.title && <SourceQuote source={{ quote: row.quote, title: row.title, page: row.page, url: row.url }} />}
      {!row.quote && <p className="muted">{row.status === "error" ? "The reading of this value failed." : "The report does not state it."}</p>}
      {decision && <p>{DECISIONS[decision.state]} by {decision.by}, {day(decision.at)}.{decision.note ? ` “${decision.note}”` : ""}</p>}
      {row.approved_by && !decision && <p>Approved by {row.approved_by}.</p>}
      {editable && row.status !== "error" && (correcting ? (
        <>
          <Field label={`Correct ${field.name}${field.unit ? ` (${field.unit})` : ""}`}>
            {field.type === "boolean"
              ? <select value={typed} onChange={(e) => setTyped(e.target.value)}><option value="">Choose</option><option value="yes">Yes</option><option value="no">No</option></select>
              : <input type={NUMERIC.has(field.type) ? "number" : "text"} step="any" value={typed} onChange={(e) => setTyped(e.target.value)} />}
          </Field>
          <Failure of={decide.error} />
          <div className="tb-actions">
            <button type="button" disabled={!ready || decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate({ kind: "correct", value: typedValue(), note: "" })}>Save</button>
            <button type="button" className="secondary" onClick={() => setCorrecting(false)}>Cancel</button>
          </div>
        </>
      ) : (
        <>
          <Failure of={decide.error} />
          <div className="tb-actions">
            <button type="button" className="secondary" onClick={() => { setTyped(""); setCorrecting(true); }}><Icon name="Edit" />Correct</button>
            {stated && decision?.state !== "rejected" && <button type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ kind: "reject", note: "" })}>Reject</button>}
            {decision && <button type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ kind: "undo" })}>Undo</button>}
          </div>
        </>
      ))}
    </SidePanel>
  );
}
