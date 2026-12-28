import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { LoadError } from "../../../components/LoadError";
import { VERDICTS, gainText, verdictReason } from "../../../lib/accuracy";
import { projectApi, projectKeys, type ProposalChange } from "../../../lib/argusProjects";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { when } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import type { Try } from "../../../types";
import { changeLines } from "./changeLines";

type FieldName = (fieldId: string) => string;

const NOT_MEASURED: Record<Try["status"], string> = { running: "Running", failed: "Failed", done: "No checked value" };
const KINDS: Record<string, string> = {
  instruction: "new instruction", search_terms: "new search terms", unit_text: "reading of a unit", tools: "other tools", tools_to_try: "other tools",
  widen_check: "wider check", always_review: "always reviewed", verifier_disagrees: "always reviewed",
};

/** The result in one or two words, also where nothing could be measured. */
const resultOf = (t: Try) => (t.gain ? VERDICTS[t.gain.verdict] : t.status === "done" && t.review_only ? "Review rules only" : NOT_MEASURED[t.status]);

function titleOf(t: Try, fieldName: FieldName): string {
  if (t.kind) return `${fieldName(t.field_id ?? "")}: ${KINDS[t.kind] ?? t.kind}`;
  const [first, ...more] = changeLines(t.change as ProposalChange, fieldName);
  return first ? `${first}${more.length > 0 ? `, and ${more.length} more` : ""}` : "Own change, not recorded";
}

/** The log of the project's dry runs: what each was expected to do, what came out and whether it was adopted. */
export function Tries({ projectId, fieldName }: { projectId: string; fieldName: FieldName }) {
  const { data: tries, isError, error } = useQuery({ queryKey: projectKeys.tries(projectId), queryFn: () => projectApi.tries(projectId), staleTime: 0 });
  const [picked, setPicked] = useState<string | null>(null);
  const showPanel = useShowPanel();
  const { shown, search } = useListSearch(tries ?? [], (t) => `${titleOf(t, fieldName)} ${t.expected ?? ""}`, "Search what was tried");
  const open = tries?.find((t) => t.workbench_id === picked);
  const heading = open ? titleOf(open, fieldName) : "";
  const lines = open ? changeLines(open.change as ProposalChange, fieldName).join("\n") : "";
  const selection = useMemo<PanelSelection | null>(
    () => (open ? { title: heading, tabs: {}, panes: [{ id: "try", label: "Try", content: <TryDetail t={open} lines={lines} /> }] } : null),
    [open, heading, lines],
  );
  useContextSelection(selection);

  if (isError) return <LoadError what="What was tried" error={error} />;
  if (!tries?.length) return null;
  return (
    <section aria-labelledby="aprj-tries">
      <h2 id="aprj-tries" className="aprj-sub">What was tried</h2>
      <p className="muted">Every dry run is kept, also those that brought nothing. The agent does not propose the same wording again when it brought nothing.</p>
      {search}
      <div className="scroll-box aprj-dry" role="region" aria-label="Tries" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Change</th><th scope="col">Expected</th><th scope="col">Result</th><th scope="col">Adopted</th></tr>
          </thead>
          <tbody>
            {shown.map((t) => (
              <tr key={t.workbench_id}>
                <th scope="row">
                  <button type="button" className="link-button aprj-try-title" aria-pressed={t.workbench_id === picked} onClick={() => { setPicked(t.workbench_id); showPanel(); }}>{titleOf(t, fieldName)}</button>
                  <small className="aprj-route">{when(t.started_at)}</small>
                </th>
                <td className="aprj-dry-cell">{t.expected ?? "–"}</td>
                <td>{resultOf(t)}{t.gain && <small className="aprj-route aprj-under">{gainText(t.gain)}</small>}</td>
                <td>{t.adopted_at ? when(t.adopted_at) : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function TryDetail({ t, lines }: { t: Try; lines: string }) {
  return (
    <>
      <p><strong>{resultOf(t)}.</strong> {t.gain && verdictReason(t.gain)}</p>
      {t.gain && <p className="muted">{gainText(t.gain)}, of {t.gain.values} checked values.</p>}
      {t.expected && <><h3 className="aprj-sub">Expected</h3><p>{t.expected}</p></>}
      <h3 className="aprj-sub">What it changed</h3>
      {lines ? <ul className="aprj-prop-change">{lines.split("\n").map((line) => <li key={line}>{line}</li>)}</ul> : <p className="muted">Not recorded.</p>}
      <p className="muted">Tried {when(t.started_at)} by {t.started_by} on {t.companies} companies.{t.adopted_at && ` Adopted ${when(t.adopted_at)} by ${t.adopted_by}.`}</p>
    </>
  );
}
