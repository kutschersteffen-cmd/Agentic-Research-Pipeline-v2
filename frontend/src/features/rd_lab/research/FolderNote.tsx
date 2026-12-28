import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { dateText } from "../../../lib/runs";
import { Failure, Note, useRights } from "../../../pages/theme-builder/parts";
import { approve, enterFigures, exportFolder, startAgent, useFolderAction } from "./api";
import { contentOf, stepOf, type FolderView, type GivenFigures, type Step } from "./contents";
import { FiguresWindow } from "./FiguresWindow";
import { folderHref, OBJECTION, stepName } from "./words";

const WORK: Record<Step, string> = {
  question: "The agent writes the plan and the searches", sources: "The agent searches studies and reads their abstracts", findings: "The agent reads the studies, one by one",
  assumptions: "The agent takes the companies’ figures and proposes the effects", calculation: "ARP calculates", check: "A second model calculates the values with its own program", report: "The agent writes the report",
};
const AFTER: Partial<Record<Step, string>> = {
  sources: "The agent then reads them and proposes the assumptions.", assumptions: "ARP then calculates, a second model checks, and the agent writes the report.", report: "This completes the research.",
};
const QUESTION: Partial<Record<Step, string>> = { sources: "Do these studies fit the question?", assumptions: "Are the assumptions right?", report: "Is the report right?" };

/** Where the whole folder stands and the one thing to do about it, on every step's page. */
export function FolderNote({ folder, shown, unsaved }: { folder: FolderView; shown: Step; unsaved: boolean }) {
  const { canEdit, mayApprove } = useRights();
  const [entering, setEntering] = useState<string | null>(null);
  const follow = () => { window.location.hash = folderHref(folder.folder_id); }; // the page then shows the step the agent works on
  const run = useFolderAction(folder.folder_id, () => startAgent(folder.folder_id), follow);
  const accept = useFolderAction(folder.folder_id, (step: Step) => approve(folder, step), follow);
  const enter = useFolderAction(folder.folder_id, (given: GivenFigures) => enterFigures(folder.folder_id, given), () => { setEntering(null); follow(); });
  const { next_step: next, next_state: state } = folder;
  const go = (label: string, secondary = false) => canEdit && (
    <button type="button" className={secondary ? "secondary" : undefined} disabled={run.isPending} aria-busy={run.isPending} onClick={() => run.mutate(undefined)}><Icon name={secondary ? "Refresh" : "Start"} />{label}</button>
  );
  const link = (step: Step, text: string) => step !== shown && <a className="button-link secondary" href={folderHref(folder.folder_id, step)}>{text}</a>;

  if (folder.run?.state === "running") {
    const at = folder.run.step ?? "question";
    return <Note tone="run" action={link(at, `Open ${stepName(at).toLowerCase()}`)}><strong><span className="rs-wheel" aria-hidden="true" />{WORK[at]}</strong><p>You can leave this page; the work goes on in the background.</p></Note>;
  }
  if (next === null) {
    const { approval } = stepOf(folder, "report").record!;
    return (
      <Note tone="good" action={<div className="tb-actions"><WorkButton className="secondary" onClick={() => exportFolder(folder.folder_id)}><Icon name="Download" />Export folder</WorkButton><a className="button-link secondary" href={folderHref(folder.folder_id, "watch")}>Watch new reports</a></div>}>
        <strong>Complete</strong><p>{approval ? `Approved by ${approval.by} on ${dateText(approval.at)}. ` : ""}Change a source or an assumption to run it again.</p>
      </Note>
    );
  }
  if (state === "to_approve") return (
    <>
      <Note tone="warn" action={next !== shown ? link(next, `Open ${stepName(next).toLowerCase()}`) : mayApprove(null) && (
        <button type="button" disabled={unsaved || accept.isPending} aria-busy={accept.isPending} onClick={() => accept.mutate(next)}><Icon name="Approve" />{next === "report" ? "Approve" : "Approve and continue"}</button>
      )}>
        <strong>{next === shown ? QUESTION[next] : `${stepName(next)} wait${next === "report" ? "s" : ""} for approval`}</strong>
        <p>{unsaved ? "Save or discard your changes before you approve." : mayApprove(null) ? AFTER[next] : `An approver decides. ${AFTER[next]}`}</p>
      </Note>
      <Failure of={accept.error} />
    </>
  );
  if (state === "problem") return (
    <>
      <Note tone="warn" action={<div className="tb-actions">{link("check", "Open check")}{link("assumptions", "Open assumptions")}{go("Check again", true)}</div>}>
        <strong>The check found something</strong><p>Correct the assumptions, let the second model check again{mayApprove(null) && stepOf(folder, "check").record?.problems?.some((p) => p.startsWith(OBJECTION)) ? ", or overrule an objection that does not hold" : ""}.</p>
      </Note>
      <Failure of={run.error} />
    </>
  );
  const failed = folder.run?.state === "failed" ? folder.run.message : null;
  const companies = next === "assumptions" && failed ? (contentOf(folder, "question")?.companies ?? []).filter((c) => failed.includes(c)) : [];
  return (
    <>
      {(failed || next !== "question" || contentOf(folder, "question")) && (
        <Note tone={failed ? "bad" : undefined} action={(
          <div className="tb-actions">
            {canEdit && companies.map((c) => <button key={c} type="button" onClick={() => setEntering(c)}><Icon name="Edit" />Enter figures of {c}</button>)}
            {go(failed ? "Try again" : "Continue", companies.length > 0)}
          </div>
        )}>
          <strong>{failed ? "The agent stopped" : `Next: ${stepName(next).toLowerCase()}`}</strong>
          <p>{failed || "The agent goes on from here and stops at the next approval."}{companies.length > 0 && " The agent never estimates figures. Enter them from the annual report, then it goes on."}</p>
        </Note>
      )}
      <Failure of={run.error} />
      {entering && (
        <FiguresWindow company={entering} given={contentOf(folder, "question")?.figures.find((g) => g.company === entering)} busy={enter.isPending} error={enter.error}
          onSave={enter.mutate} onClose={() => setEntering(null)} />
      )}
    </>
  );
}
