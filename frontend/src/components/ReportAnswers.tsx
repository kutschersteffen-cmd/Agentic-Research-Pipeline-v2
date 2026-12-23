import type { S } from "../types";

/** What the report said to the questions of a rule: question, answer, and the quote with its page. */
export function ReportAnswers({ answers }: { answers: S["RuleQuestionAnswer"][] }) {
  return (
    <ul className="report-answers">
      {answers.map((a) => (
        <li key={a.question}>
          {a.question} <strong>{a.answer === "yes" ? "Yes" : "No"}</strong>
          <q>{a.quote}</q>
          <span className="muted">{a.page ? `${a.document}, page ${a.page}` : a.document}</span>
        </li>
      ))}
    </ul>
  );
}
