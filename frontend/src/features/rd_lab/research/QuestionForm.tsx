import { useDeferredValue, useId, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { dateText } from "../../../lib/runs";
import { errorDetail } from "../../../lib/themeLayers";
import { Failure, Field } from "../../../pages/theme-builder/parts";
import { useCompanyNames, useFilingYears } from "./api";
import type { GivenFigures, Question } from "./contents";
import { FiguresWindow } from "./FiguresWindow";

const EMPTY: Question = { question: "", companies: [], figures: [], plan: "", searches: [], counter_searches: [] };
const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

/** The question and its companies. With `question` it changes an existing one and also shows the agent's plan and searches. */
export function QuestionForm({ question, save, busy, error, onSave, onCancel }: {
  question?: Question; save: string; busy: boolean; error: unknown; onSave: (question: Question) => void; onCancel: () => void;
}) {
  const names = useId();
  const [draft, setDraft] = useState(question ?? EMPTY);
  const [typed, setTyped] = useState("");
  const [searches, setSearches] = useState(draft.searches.join("\n"));
  const [counter, setCounter] = useState(draft.counter_searches.join("\n"));
  const [entering, setEntering] = useState<string | null>(null);
  const [missing, setMissing] = useState("");
  const found = useCompanyNames(useDeferredValue(typed.trim()));
  const givenFor = (company: string) => draft.figures.find((g) => g.company === company);
  const asked = draft.companies.filter((c) => !givenFor(c));
  const years = useFilingYears(asked);
  const yearOf = (company: string) => years[asked.indexOf(company)];
  const change = (part: Partial<Question>) => { setDraft((d) => ({ ...d, ...part })); setMissing(""); };
  const withTyped = () => (typed.trim() && !draft.companies.includes(typed.trim()) ? [...draft.companies, typed.trim()] : draft.companies);
  const add = () => { change({ companies: withTyped() }); setTyped(""); };
  const remove = (company: string) => change({ companies: draft.companies.filter((c) => c !== company), figures: draft.figures.filter((g) => g.company !== company) });
  const keepFigures = (given: GivenFigures) => { change({ figures: [...draft.figures.filter((g) => g.company !== given.company), given] }); setEntering(null); };
  const unsaved = JSON.stringify([draft, searches, counter]) !== JSON.stringify([question ?? EMPTY, (question ?? EMPTY).searches.join("\n"), (question ?? EMPTY).counter_searches.join("\n")]);
  const { question: leaving } = useLeaveQuestion(unsaved || typed !== "", () => undefined);

  const send = (e: FormEvent) => {
    e.preventDefault();
    if (typed.trim()) return add(); // it is checked for figures first
    if (!draft.question.trim()) return setMissing("Write the question first.");
    if (!draft.companies.length) return setMissing("Add at least one company.");
    const open = asked.find((c) => yearOf(c)?.isPending);
    if (open) return setMissing(`Still looking for the figures of ${open}. Try again in a moment.`);
    const without = asked.find((c) => noFigures(yearOf(c)?.error));
    if (without) return setMissing(`Enter the figures of ${without} first.`);
    onSave({ ...draft, question: draft.question.trim(), searches: lines(searches), counter_searches: lines(counter) });
  };
  return (
    <form className="tb-form" onSubmit={send}>
      {leaving}
      <Field label="Question"><textarea rows={3} value={draft.question} maxLength={4000} placeholder="What does a 30 percent higher copper price do to the cash flows of cable makers?" onChange={(e) => change({ question: e.target.value })} /></Field>
      <div className="tb-fields">
        <Field label="Companies">
          <input list={names} value={typed} maxLength={200} placeholder="Type a name and press Enter" onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
        </Field>
        <datalist id={names}>{found.data?.map((name) => <option key={name} value={name} />)}</datalist>
        <button type="button" className="secondary" disabled={!typed.trim()} onClick={add}><Icon name="Add" />Add company</button>
      </div>
      {draft.companies.length > 0 && (
        <ul className="rs-lines" aria-label="Companies of the question">
          {draft.companies.map((company) => {
            const given = givenFor(company);
            const year = yearOf(company);
            return (
              <li key={company}>
                <div>
                  {company}
                  <small data-missing={noFigures(year?.error)}>
                    {given ? `Your figures: ${given.source}` : year?.isPending ? "Looking for its figures at the SEC…" : year?.data ? figuresOf(year.data) : `${errorDetail(year?.error)}${noFigures(year?.error) ? " Enter the figures from its annual report." : ""}`}
                  </small>
                </div>
                <button type="button" className="secondary" aria-label={`${given ? "Change" : "Enter"} figures of ${company}`} onClick={() => setEntering(company)}>{given ? "Change figures" : "Enter figures"}</button>
                <button type="button" className="secondary" aria-label={`Remove ${company}`} onClick={() => remove(company)}>Remove</button>
              </li>
            );
          })}
        </ul>
      )}
      {question && (
        <>
          <Field label="Plan (left empty, the agent writes it with the searches)"><textarea rows={4} value={draft.plan} maxLength={4000} onChange={(e) => change({ plan: e.target.value })} /></Field>
          <Field label="Searches for studies, one per line, up to 6"><textarea rows={3} value={searches} onChange={(e) => setSearches(e.target.value)} /></Field>
          <Field label="Searches for the opposite, one per line, up to 3"><textarea rows={3} value={counter} onChange={(e) => setCounter(e.target.value)} /></Field>
        </>
      )}
      {missing && <p className="tb-failure" role="alert">{missing}</p>}
      <Failure of={error} />
      <div className="tb-actions">
        <button type="submit" disabled={busy} aria-busy={busy}>{save}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
      {entering && <FiguresWindow company={entering} given={givenFor(entering)} onSave={keepFigures} onClose={() => setEntering(null)} />}
    </form>
  );
}

/** The SEC has nothing usable for this company, as opposed to: it did not answer now. */
const noFigures = (error: unknown) => error instanceof Error && error.message.startsWith("422");

const figuresOf = ({ period_end: end, missing }: { period_end: string | null; missing: string[] }) =>
  `Figures from the 10-K${end ? ` for the year to ${dateText(`${end}T00:00`)}` : ""}${missing.length ? `. Not stated on their own: ${missing.join(", ").replaceAll("_", " ")}` : ""}`;
