import { useQuery } from "@tanstack/react-query";
import { projectHref, runPlanQuery } from "../../lib/argusProjects";
import { gapText, taskHref, type DryRunStep, type PlanTask, type ProjectGaps } from "../../lib/plans";
import { dollars } from "../../lib/runReview";
import { useListSearch } from "../../lib/useListSearch";

/** What a plan shows beyond its steps when it comes from a task file or works on an Argus project (spec task-files). */

const WHO = { arp: "ARP", person: "You", missing: "Not possible yet" };
const count = (n: number, word: string, plural = `${word}s`) => `${n} ${n === 1 ? word : plural}`;

export function FromTask({ task }: { task: PlanTask }) {
  return <p className="ag-lead"><a href={taskHref(task.task_id, task.version)}>From the task: {task.name}, version {task.version}</a></p>;
}

/** `over`: the plan has ended, so nothing waits for the person any more. */
export function FileSteps({ task, over }: { task: PlanTask; over: boolean }) {
  return (
    <>
      <h3 id="file-steps">Steps of the file</h3>
      <div className="scroll-box ag-file-steps" role="region" aria-labelledby="file-steps" tabIndex={0}>
        <table className="data-table phone-rows">
          <thead><tr><th>#</th><th>Step</th><th>Who</th><th>Note</th></tr></thead>
          <tbody>
            {task.file_steps.map((f) => (
              <tr key={f.number}><td data-label="#">{f.number}</td><td data-label="Step">{f.text}</td><td data-label="Who" className={over && f.who === "person" ? undefined : `ag-who-${f.who}`}>{WHO[f.who]}</td><td data-label="Note">{f.note}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** What a `read_reports` step of a draft will read and cost. */
export function WillRead({ step }: { step: DryRunStep }) {
  const plan = useQuery(runPlanQuery(String(step.params.project_id)));
  const scope = plan.data?.scopes[(step.params.scope ?? "new") as "new" | "all" | "failed"];
  if (!scope) return plan.error ? <>: what it will read could not be loaded</> : null;
  const cost = scope.expected_cost_usd === null ? "cost unknown" : `about ${dollars(scope.expected_cost_usd)}`;
  return <>: {count(scope.companies.length, "company", "companies")}, {count(scope.documents, "document")}, {cost}</>;
}

/** The result of a finished `list_gaps` step. */
export function Gaps({ result }: { result: ProjectGaps }) {
  const { shown, search } = useListSearch(result.gaps, (g) => `${g.company} ${gapText(g)}`, "Find a company");
  return (
    <>
      <p><b>{count(result.ready, "value")} ready to hand over</b>{result.year && ` for ${result.year}`}. <a href={projectHref(result.project_id, "results/handover")}>Open the hand-over</a></p>
      <h3 id={`missing-${result.project_id}`}>What is missing</h3>
      {result.gaps.length === 0 ? <p>Nothing is missing.</p> : (
        <>
          {search}
          <div className="scroll-box ag-gaps" role="region" aria-labelledby={`missing-${result.project_id}`} tabIndex={0}>
            <table className="data-table phone-rows">
              <thead><tr><th>Company</th><th>Why</th></tr></thead>
              <tbody>{shown.map((g) => <tr key={g.company_id}><td data-label="Company">{g.company}</td><td data-label="Why">{gapText(g)}</td></tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
