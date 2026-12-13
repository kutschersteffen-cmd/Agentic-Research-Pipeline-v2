import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { FileLink } from "../../components/FileLink";
import { ScreenHead } from "../../components/ScreenHead";
import { ROW_TABS, assessApi, companyScreenHref, oneDecimal, useFrameworkChoice, type CompanyRow, type HandoffResult, type SavedAssessment } from "../../lib/frameworkAssess";
import { useMe } from "../../lib/reviewer";
import { FrameworkSwitch } from "./FrameworkSwitch";
import { PillarDots } from "./marks";
import { PlanChart } from "./PlanChart";
import "../../styles/planAssessment.css";

/** `#/transition/plans?fw=<framework_id>` (spec design-studio-part2, slice 8): the framework's companies on a credibility
 * against feasibility chart and in one table, with the run, CSV and StewardIQ grade buttons for analysts. */
export function PlanAnalysis() {
  const me = useMe();
  const { frameworks, chosen, select } = useFrameworkChoice();
  const q = useQuery({ queryKey: ["framework-companies", chosen], queryFn: () => assessApi.companies(chosen) });
  const [tab, setTab] = useState("all");
  const rows = q.data?.companies ?? [];
  const shown = rows.filter(ROW_TABS.find(([key]) => key === tab)![2]);
  const canRun = me?.role === "analyst" || me?.role === "approver";
  return (
    <div className="page ti-page scr-page pa-page ds-page">
      <ScreenHead reportTitle
        crumbs={[["Plan assessment"]]}
        title="Plan assessment"
        lead="Each company's transition plan against the framework's barriers: how credible the plan is, how feasible it is, and the grade the scoring rules give it."
        aside={<FrameworkSwitch frameworks={frameworks} chosen={chosen} onSelect={(id) => { setTab("all"); select(id); }} />}
      />
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.isPending && <p className="muted" role="status">Loading…</p>}
      {q.data && (
        <>
          {canRun && <RunBar key={chosen} frameworkId={chosen} />}
          <PlanChart rows={rows} />
          <div className="sub-nav ti-tabs" role="tablist" aria-label="Companies">
            {ROW_TABS.map(([key, label, test]) => (
              <button key={key} type="button" role="tab" aria-selected={key === tab} className={key === tab ? "nav-tab active" : "nav-tab"} onClick={() => setTab(key)}>
                {label} <span className="mono">{rows.filter(test).length}</span>
              </button>
            ))}
          </div>
          {rows.length === 0 ? <p className="muted">No company has plan inputs in this framework yet.</p> : <CompanyTable rows={shown} frameworkId={chosen} />}
        </>
      )}
    </div>
  );
}

function RunBar({ frameworkId }: { frameworkId: string }) {
  const [saved, setSaved] = useState<SavedAssessment | null>(null);
  const [sent, setSent] = useState<HandoffResult | null>(null);
  const run = useMutation({ mutationFn: () => assessApi.run(frameworkId), onSuccess: (a) => { setSaved(a); setSent(null); } });
  const send = useMutation({ mutationFn: (assessmentId: string) => assessApi.handoff(frameworkId, assessmentId), onSuccess: setSent });
  const error = run.error ?? send.error;
  return (
    <div className="pa-run">
      <div className="toolbar">
        <button type="button" className="primary" disabled={run.isPending} onClick={() => run.mutate()}>Run assessment</button>
        {saved && (
          <>
            <span role="status">Assessment {saved.assessment_id} saved.</span>
            <FileLink className="button-link" url={assessApi.csvUrl(frameworkId, saved.assessment_id)} name={`${saved.assessment_id}.csv`}>Export CSV</FileLink>
            <button type="button" disabled={send.isPending} onClick={() => send.mutate(saved.assessment_id)}>Send grades to StewardIQ</button>
          </>
        )}
      </div>
      {sent && <p role="status">{Object.keys(sent.sent).length} grades sent to StewardIQ, {sent.skipped.length} skipped.</p>}
      {error && <p className="error-text" role="alert">{(error as Error).message}</p>}
    </div>
  );
}

function CompanyTable({ rows, frameworkId }: { rows: CompanyRow[]; frameworkId: string }) {
  return (
    <div className="table-wrap">
      <table className="data-table pa-table">
        <thead>
          <tr><th>Company</th><th>Sector</th><th>Credibility</th><th>Feasibility</th><th>R T D E</th><th>Score</th><th>Grade</th><th>Conclusion</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.issuer_ref}>
              <td>
                <a href={companyScreenHref(r.issuer_ref, frameworkId)} className="ti-company">{r.company}</a>
                {r.provisional && <span className="pa-tag">Provisional</span>}
              </td>
              <td>{r.sector ?? "—"}</td>
              <td className="mono">{oneDecimal(r.credibility)}</td>
              <td className="mono">{oneDecimal(r.feasibility)}</td>
              <td><PillarDots pillars={r.pillars} /></td>
              <td className="mono">{oneDecimal(r.final_score)}{r.capped && <span className="pa-tag">capped</span>}</td>
              <td>{r.grade ?? "—"}</td>
              <td>{r.conclusion}</td>
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={8} className="muted">No company in this tab.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
