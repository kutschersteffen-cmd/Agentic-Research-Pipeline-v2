import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { dateText } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import { InvolvementRules } from "./InvolvementRules";
import { VerdictText } from "./VerdictText";
import { collect, exportInvolvement, hasEvidence, pct, useInvolvementChange, VERDICTS, type ActivityVerdict, type Overview } from "./involvement";
import "./company360.css";
import "./involvement.css";

type Props = { companyId: string; overview: Overview; open: string | null; onOpen: (activity: ActivityVerdict) => void };

const names = (list: { name: string }[]) => list.map((a) => a.name).join(", ");

/** What a person has to look at before the verdicts below can be trusted. */
function Notes({ overview: o }: { overview: Overview }) {
  const outdated = o.activities.filter((a) => a.evidence_outdated);
  const dropped = o.activities.filter((a) => o.dropped_corrections.some((d) => d.activity === a.activity));
  return (
    <>
      {o.collection === "failed" && <p className="error-text" role="alert">The evidence could not be collected: {o.collection_error || "the reason is not known"}</p>}
      {dropped.length > 0 && <p className="inv-note"><Icon name="Alert" />A corrected fit was dropped, because its text changed. Open to answer it again: {names(dropped)}.</p>}
      {outdated.length > 0 && <p className="inv-note"><Icon name="Outdated" />Evidence is outdated, because a definition or its search words changed. Collect again: {names(outdated)}.</p>}
      {hasEvidence(o) && o.newer_year_available && <p className="inv-note"><Icon name="Outdated" />Revenue of a newer year than {o.year} is there. Collect again to use it.</p>}
    </>
  );
}

function ConfirmedBy({ activity: { confirmed, changed_since_confirmed: changed } }: { activity: ActivityVerdict }) {
  if (!confirmed) return <>–</>;
  return changed ? <span className="inv-changed">Changed since confirmed</span> : <>{confirmed.confirmed_by}, {dateText(confirmed.confirmed_at)}</>;
}

/** The block "Controversial activities" of the ledger (spec non-involvement-verdict, slice 3). */
export function ControversialActivities({ companyId, overview: o, open, onOpen }: Props) {
  const me = useMe();
  const mayAct = !!me && me.role !== "viewer";
  const [rulesOpen, setRulesOpen] = useState(false);
  const [exportError, setExportError] = useState("");
  const start = useInvolvementChange(companyId, () => collect(companyId));
  const running = o.collection === "running";
  const evidence = hasEvidence(o);

  const button = mayAct && (
    <WorkButton className={evidence ? "secondary" : "co-primary"} disabled={running || (!evidence && !o.newer_year_available)} onClick={() => start.mutateAsync(undefined).catch(() => undefined)}>
      <Icon name={evidence ? "Refresh" : "Start"} />{evidence ? "Collect again" : "Collect evidence"}
    </WorkButton>
  );
  const tools = (
    <div className="inv-tools">
      <button type="button" className="secondary" onClick={() => setRulesOpen(true)}><Icon name="Rule" />Rules</button>
      {evidence && <WorkButton className="secondary" onClick={() => exportInvolvement(companyId, o.year).then(() => setExportError(""), (e) => setExportError(apiMessage(e)))}><Icon name="Download" />Export</WorkButton>}
      {evidence && button}
    </div>
  );
  const { shown, search } = useListSearch(o.activities, (a) => `${a.name} ${VERDICTS[a.verdict]}`, "Search activities", true, "Nothing matches.", tools);

  return (
    <div className="inv">
      <Notes overview={o} />
      {start.isError && <p className="error-text" role="alert">{apiMessage(start.error)}</p>}
      {exportError && <p className="error-text" role="alert">{exportError}</p>}
      {evidence ? (
        <>
          <KeyFigures figures={[
            { label: "Unexplained revenue", value: o.unexplained_pct === null ? "Not known" : pct(o.unexplained_pct),
              note: o.unexplained_pct === null ? "An amount is missing or in another currency" : "of group revenue, in no described segment" },
            { label: "Collected", value: o.collected_at ? dateText(o.collected_at) : "", note: running ? "Collecting again…" : undefined },
          ]} />
          {search}
          <div className="scroll-box">
            <table className="co-table phone-rows inv-table" aria-label="Controversial activities">
              <thead><tr><th scope="col">Activity</th><th scope="col">Proposed verdict</th><th scope="col">Confidence</th><th scope="col">Confirmed by</th></tr></thead>
              <tbody>
                {shown.map((a) => (
                  <tr key={a.activity} aria-current={a.activity === open || undefined} onClick={() => onOpen(a)}>
                    <td data-name><button type="button" className="row-pick">{a.name}</button></td>
                    <td><VerdictText verdict={a.verdict} /></td>
                    <td data-label="Confidence">{a.confidence ?? "–"}</td>
                    <td data-label="Confirmed by"><ConfirmedBy activity={a} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted">Rules version {o.rules_version}. A verdict is a proposal until a person confirms it.</p>
        </>
      ) : (
        <div className="inv-empty">
          {running ? <p className="loading" role="status">Collecting evidence for {o.activities.length} activities…</p> : <p>No evidence collected yet.</p>}
          {!running && !o.newer_year_available && <p className="muted">Extract revenue by segment first.</p>}
          <div className="inv-tools">{button}<button type="button" className="secondary" onClick={() => setRulesOpen(true)}><Icon name="Rule" />Rules</button></div>
        </div>
      )}
      {rulesOpen && <InvolvementRules mayEdit={mayAct} onClose={() => setRulesOpen(false)} />}
    </div>
  );
}
