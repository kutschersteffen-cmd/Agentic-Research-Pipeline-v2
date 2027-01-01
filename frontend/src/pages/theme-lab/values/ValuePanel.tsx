import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Failure, SidePanel } from "../../theme-builder/parts";
import { SourceOriginal } from "../../theme-builder/RatingEvidence";
import { refOf, useThemeAction, type ThemeState } from "../../theme-builder/themeApi";
import { shortName, valueText } from "./kinds";
import { Override } from "./ReviewValues";
import { valueProposal } from "./valuesLogic";
import { decideValue, type ThemeValues, type ValueField, type ValueRow, type ValueVerdict } from "./valuesApi";

const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const DECISIONS = { approved: "Approved", corrected: "Corrected", rejected: "Rejected" } as const;

/** One value of one company: the quote with its source, why it is doubtful, who decided it, and, while the list is not submitted, Correct and Reject. */
export function ValuePanel({ theme, view, row, field, editable, onClose }: { theme: ThemeState; view: ThemeValues; row: ValueRow; field: ValueField; editable: boolean; onClose: () => void }) {
  const [correcting, setCorrecting] = useState(false);
  const decide = useThemeAction((v: ValueVerdict) => decideValue(refOf(theme), row, v), () => setCorrecting(false));
  const shown = valueText(row, field);
  const read = row.decision?.state === "rejected" ? valueProposal(row) : row.text; // what ARP read, when the value above says something else
  const { decision } = row;
  const stated = row.status === "clear" || row.status === "doubtful";
  return (
    <SidePanel title={`${row.name}: ${shortName(field)}`} onClose={onClose}>
      <h3>{shown ?? (row.status === "error" ? "Not read" : "Not stated")}</h3>
      {read && read !== shown && <p>ARP read: {read}</p>}
      {row.period && <p>Period: {row.period}</p>}
      {row.confidence !== null && <p>Confidence {Math.round(row.confidence * 100)} %</p>}
      {row.reasons.length > 0 && <><h4>Why it is doubtful</h4><ul className="tl-open">{row.reasons.map((r) => <li key={r}>{r}</li>)}</ul></>}
      {!!row.warnings?.length && <p className="muted">{row.warnings.join(" ")}</p>}
      {row.quote && <SourceOriginal source={{ quote: row.quote, title: row.title ?? "Source not known", page: row.page, url: row.url }} />}
      {!row.quote && <p className="muted">{row.status === "error" ? "The reading of this value failed." : "The report does not state it."}</p>}
      {decision && <p>{DECISIONS[decision.state]} by {decision.by}, {day(decision.at)}.{decision.note ? ` “${decision.note}”` : ""}</p>}
      {editable && row.status !== "error" && (correcting ? (
        <>
          <Failure of={decide.error} />
          <Override row={row} view={view} busy={decide.isPending} onSave={(value) => decide.mutate({ kind: "correct", value, note: "" })} onCancel={() => setCorrecting(false)} />
        </>
      ) : (
        <>
          <Failure of={decide.error} />
          <div className="tb-actions">
            <button type="button" className="secondary" onClick={() => setCorrecting(true)}><Icon name="Edit" />Correct</button>
            {stated && decision?.state !== "rejected" && <button type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ kind: "reject", note: "" })}>Reject</button>}
            {decision && <button type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ kind: "undo" })}>Undo</button>}
          </div>
        </>
      ))}
    </SidePanel>
  );
}
