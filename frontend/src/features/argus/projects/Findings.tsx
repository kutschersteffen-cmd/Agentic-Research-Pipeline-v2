import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoadError } from "../../../components/LoadError";
import { CAUSES } from "../../../lib/accuracy";
import { projectApi, projectKeys } from "../../../lib/argusProjects";
import { errorDetail } from "../../../lib/barrier";
import type { FindingsBook } from "../../../types";

type ErrorKind = FindingsBook["entries"][number];
type LearnedRule = FindingsBook["rules"][number];
type FieldName = (fieldId: string) => string;

const STATES: Record<ErrorKind["state"], string> = {
  learned: "Rule learned, holds from the next run",
  to_try: "Try the proposal below",
  ask_model: "Ask a model for a better instruction",
  person: "A person has to decide",
  settled: "Settled",
};
const NEEDS_PERSON = new Set<ErrorKind["state"]>(["to_try", "ask_model", "person"]);

/** What the project's errors taught: each kind of error with its strategy, and the rules the agent put live by itself. */
export function Findings({ projectId, canEdit, fieldName }: { projectId: string; canEdit: boolean; fieldName: FieldName }) {
  const { data: book, isError, error } = useQuery({ queryKey: projectKeys.findings(projectId), queryFn: () => projectApi.findings(projectId), staleTime: 0 });
  if (isError) return <LoadError what="The findings book" error={error} />;
  if (!book?.updated_at) return null;
  return (
    <section aria-labelledby="aprj-find">
      <h2 id="aprj-find" className="aprj-sub">Findings book</h2>
      <p>{summary(book)}</p>
      {book.entries.length > 0 && <Kinds entries={book.entries} fieldName={fieldName} />}
      {(book.schema_notes ?? []).length > 0 && <SchemaNotes notes={book.schema_notes ?? []} fieldName={fieldName} />}
      {book.rules.length > 0 && <Rules projectId={projectId} rules={book.rules} canEdit={canEdit} fieldName={fieldName} />}
    </section>
  );
}

function summary({ open_cases: open, settled_cases: settled, open_figures: figures, late_figures: late, special_cases: cases }: FindingsBook): string {
  const parts = [open === 0 ? "No checked value is open." : `${open} checked ${open === 1 ? "value is" : "values are"} open, ${settled} settled.`];
  if (figures > 0) parts.push(`${figures} printed ${figures === 1 ? "figure has" : "figures have"} no agreed explanation yet.`);
  if (late > 0) parts.push(`${late} ${late === 1 ? "value was" : "values were"} found only when ARP asked again.`);
  const byRule = cases.reduce((n, c) => n + c.by_rule, 0);
  const toPerson = cases.reduce((n, c) => n + c.to_person, 0);
  const unknown = cases.find((c) => c.kind === "unknown")?.to_person ?? 0;
  if (cases.length > 0) parts.push(`Special cases: ${byRule} settled by a rule, ${toPerson} for a person, ${unknown} of these of an unknown kind.`);
  return parts.join(" ");
}

function Kinds({ entries, fieldName }: { entries: ErrorKind[]; fieldName: FieldName }) {
  return (
    <div className="scroll-box aprj-dry" role="region" aria-label="Kinds of error" tabIndex={0}>
      <table className="plain-table">
        <thead>
          <tr><th scope="col">Error and field</th><th scope="col">Open</th><th scope="col">Strategy</th><th scope="col">Next step</th></tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={`${e.field_id}:${e.cause}`}>
              <th scope="row">{CAUSES[e.cause]}<small className="aprj-route">{fieldName(e.field_id)}</small></th>
              <td className="mono">{e.open} of {e.open + e.settled}</td>
              <td className="aprj-dry-cell">{e.strategy}</td>
              <td data-need={NEEDS_PERSON.has(e.state) || undefined}>{STATES[e.state]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Where the critical review found that the schema allows two readings. */
function SchemaNotes({ notes, fieldName }: { notes: NonNullable<FindingsBook["schema_notes"]>; fieldName: FieldName }) {
  return (
    <>
      <h3 className="aprj-sub">Open in the schema</h3>
      <p className="muted">The critical review found two readings of these definitions in the newest run. No value is held back for it.</p>
      <div className="scroll-box aprj-dry" role="region" aria-label="Open in the schema" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Field</th><th scope="col">Values</th><th scope="col">What is open</th></tr>
          </thead>
          <tbody>
            {notes.map((n) => (
              <tr key={`${n.field_id}:${n.text}`}>
                <th scope="row">{fieldName(n.field_id)}</th>
                <td className="mono">{n.values}</td>
                <td className="aprj-dry-cell">{n.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

const ruleText = (r: LearnedRule, fieldName: FieldName) =>
  r.kind === "stop_word" ? `${fieldName(r.on)}: a value beside "${r.word}" waits for a person` : `${r.on.replaceAll("_", " ")}: read every page that says "${r.word}"`;

function Rules({ projectId, rules, canEdit, fieldName }: { projectId: string; rules: LearnedRule[]; canEdit: boolean; fieldName: FieldName }) {
  const queryClient = useQueryClient();
  const change = useMutation({
    mutationFn: (r: LearnedRule) => projectApi.switchLearnedRule(projectId, r.rule_id, !r.active),
    onSuccess: (book) => {
      queryClient.setQueryData(projectKeys.findings(projectId), book);
      void queryClient.invalidateQueries({ queryKey: projectKeys.one(projectId), exact: true });
    },
  });
  return (
    <>
      <h3 className="aprj-sub">Rules the agent learned</h3>
      <p className="muted">Each was tried on every value known to be right before it went live.</p>
      {change.isError && <p className="error-text" role="alert">{errorDetail(change.error)}</p>}
      <div className="scroll-box aprj-dry" role="region" aria-label="Learned rules" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Rule</th><th scope="col">Helped</th><th scope="col">False alarms</th><th scope="col"><span className="visually-hidden">Action</span></th></tr>
          </thead>
          <tbody>
            {rules.map((r) => (
              <tr key={r.rule_id}>
                <th scope="row">{ruleText(r, fieldName)}{!r.active && <small className="aprj-route">Off</small>}</th>
                <td className="mono">{r.helped}</td>
                <td className="mono" data-need={(r.active && r.fired_wrongly > 0) || undefined}>{r.fired_wrongly}</td>
                <td>{canEdit && <button type="button" className="btn-ghost" disabled={change.isPending} onClick={() => change.mutate(r)}>{r.active ? "Turn off" : "Turn on"}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
