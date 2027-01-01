import { EvidenceRow } from "./EvidencePane";
import type { S } from "../types";

/** What the report said to the questions of a rule: question, answer, and the quote with its page. */
export function ReportAnswers({ answers }: { answers: S["RuleQuestionAnswer"][] }) {
  return (
    <ul className="report-answers">
      {answers.map((a, n) => (
        <li key={a.question}>
          {a.question} <strong>{a.answer === "yes" ? "Yes" : "No"}</strong>
          {a.src ? <EvidenceRow open={n === 0} source={{ title: a.document, src: a.src, page: a.page, quote: a.quote }} /> : (
            <>
              <q>{a.quote}</q>
              <span className="muted">{a.page ? `${a.document}, page ${a.page}` : a.document}</span>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}
