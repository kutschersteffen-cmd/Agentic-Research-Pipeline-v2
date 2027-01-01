import { useState, type ReactNode } from "react";
import { ReportAnswers } from "../../../components/ReportAnswers";
import type { DataPointSchema } from "../../../types";
import { isNoteOnly, ruleIdOf } from "../../../lib/fieldRules";
import { EvidencePane } from "../../../components/EvidencePane";
import { Entry } from "./FieldDetails";
import { ResultTable, type Cell, type ResultRow } from "./ResultTable";
import { NOTE_ONLY, adviceFor, answerState, brokenCount, brokenText, outcomeState, readingText, searchedText, type Answer, type Answers, type Outcome } from "./testTexts";
import { useGo } from "./place";

/** The first cell that needs a look (`tone` failed or ready), else the first one. */
function firstCell(rows: ResultRow[]): Cell {
  for (const [row, { cells }] of rows.entries()) {
    const column = cells.findIndex(([, tone]) => tone === "failed" || tone === "ready");
    if (column >= 0) return { row, column };
  }
  return { row: 0, column: 0 };
}

function AnswerDetails({ schema, fieldId, answer, state }: { schema: DataPointSchema; fieldId: string; answer: Answer; state: Answers["state"] }) {
  const field = schema.fields.find((f) => f.field_id === fieldId)!;
  const [text, tone] = answerState(answer, state);
  if (answer.state === "found") {
    return (
      <>
        <Entry label="Answer" wide>{readingText({ value: answer.value, unit: answer.unit })}</Entry>
        <Entry label="Page" wide>{[answer.document, answer.page && `page ${answer.page}`].filter(Boolean).join(", ") || "—"}</Entry>
        {answer.period_end && <Entry label="Period ends" wide>{answer.period_end}</Entry>}
        {answer.quote && <Entry label="Source" wide><EvidencePane key={`${fieldId} ${answer.company_id}`} sources={[{ title: answer.document ?? "Document", src: answer.src, page: answer.page, quote: answer.quote }]} value={answer.value} /></Entry>}
      </>
    );
  }
  return (
    <>
      <Entry label="Answer" wide><span data-tone={tone}>{text}</span></Entry>
      {answer.state === "not_found" && (
        <>
          <Entry label="Searched" wide>{searchedText(field)}</Entry>
          <Entry label="Why" wide>{answer.reason}</Entry>
          <Entry label="What you can do" wide>{adviceFor(answer.reason)}</Entry>
        </>
      )}
    </>
  );
}

function brokenAdvice(outcome: Outcome): string {
  if (outcome.answers.length > 0) return `Read the quote. If the answer is wrong, word the question more exactly.${outcome.values?.length ? " If a value is wrong, improve its extraction instructions." : ""}`;
  return "Improve the extraction instructions.";
}

function OutcomeDetails({ outcome, noteOnly, state }: { outcome: Outcome; noteOnly: boolean; state: Answers["state"] }) {
  const [text, tone] = outcomeState(outcome, state);
  return (
    <>
      <Entry label="Result" wide><span data-tone={tone}>{text}</span></Entry>
      {outcome.values?.map((v) => <Entry key={v.name} label={v.name} wide>{readingText(v)}</Entry>)}
      {outcome.first && <Entry label="First reading" wide>{readingText(outcome.first)}</Entry>}
      {outcome.second && <Entry label="Second reading" wide>{readingText(outcome.second)}</Entry>}
      {outcome.answers.length > 0 && <Entry label="Questions to the report" wide><ReportAnswers answers={outcome.answers} /></Entry>}
      {outcome.outcome === "no_answer" && <Entry label="Why" wide>{outcome.detail ?? "A field of this rule has no answer, so there was nothing to check."}</Entry>}
      {outcome.outcome === "broken" && (
        <>
          <Entry label="What happens in a real run" wide>{noteOnly ? NOTE_ONLY : "The value is kept and marked. It waits in Review with this reason."}</Entry>
          <Entry label="What you can do" wide>{brokenAdvice(outcome)}</Entry>
        </>
      )}
      {outcome.outcome === "kept" && outcome.read_twice && <Entry label="If the second reading breaks it too" wide>The value is kept, marked and sent to Review.</Entry>}
    </>
  );
}

/** The answers of a test, or its rules, left as a table with one column per company, right the chosen cell. `children`: what else can be done. */
export function TestResults({ schema, answers, mayEdit, children }: { schema: DataPointSchema; answers: Answers; mayEdit: boolean; children: ReactNode }) {
  const go = useGo(schema.schema_id);
  const [showsRules, setShowsRules] = useState(false);
  const [picked, setPicked] = useState<Cell | null>(null); // null: the first cell that needs a look
  const { state, companies, fields, rules } = answers;

  const rows: ResultRow[] = showsRules
    ? rules.map((r) => ({ key: ruleIdOf(r), name: r.sentence, cells: r.outcomes.map((o) => outcomeState(o, state)) }))
    : fields.map((f) => ({ key: f.field_id, name: f.name, cells: f.answers.map((a) => answerState(a, state)) }));
  const chosen = picked ?? firstCell(rows);
  const rule = showsRules ? rules[chosen.row] : undefined;
  const change = () => {
    if (rule) go("rules", { ruleId: ruleIdOf(rule), edit: true }); else go("", { fieldId: fields[chosen.row].field_id, edit: true });
  };

  const version = `${schema.name}, ${schema.release_flag ? "" : "draft "}v${schema.version}.`;
  const stopped = state === "stopped" ? "The test was stopped. " : state === "running" ? "The test is still running. " : "";
  return (
    <div className="swb-split">
      <section className="swb-left" aria-label="Test">
        <h2>{showsRules ? "Rules in this test" : "Test results"}</h2>
        <p className="swb-line">{version} {stopped}{showsRules ? brokenText(brokenCount(answers)) : `${answers.found} of ${answers.total} found.`}</p>
        {state === "failed" && <p className="error-text" role="alert">The test failed. Run it again.</p>}
        {rows.length ? <ResultTable label={showsRules ? "Rules in this test" : "Answers"} first={showsRules ? "Rule" : "Field"} companies={companies} rows={rows} chosen={chosen} onChoose={setPicked} />
          : <p className="muted">This schema has no rules.</p>}
        <div className="toolbar">
          {mayEdit && (rule || !showsRules) && <button type="button" onClick={change}>{showsRules ? "Change the rule" : "Change the field"}</button>}
          <button type="button" className="secondary" onClick={() => { setShowsRules(!showsRules); setPicked(null); }}>{showsRules ? "Answers" : "Rules in this test"}</button>
          {children}
        </div>
      </section>
      <section className="swb-right" aria-label="Result">
        {(rule || !showsRules) && (
          <>
            <h2>{rows[chosen.row].name}</h2>
            <p className="swb-line">{companies[chosen.column].name}</p>
            <dl className="swb-details">
              {rule
                ? <OutcomeDetails outcome={rule.outcomes[chosen.column]} noteOnly={isNoteOnly(rule, schema.fields)} state={state} />
                : <AnswerDetails schema={schema} fieldId={fields[chosen.row].field_id} answer={fields[chosen.row].answers[chosen.column]} state={state} />}
            </dl>
          </>
        )}
      </section>
    </div>
  );
}
