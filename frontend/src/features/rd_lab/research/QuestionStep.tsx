import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { saveStep, useFolderAction } from "./api";
import { contentOf, type Question } from "./contents";
import type { StepProps } from "./FolderPage";
import { QuestionForm } from "./QuestionForm";
import { GAP } from "../../../lib/gap";

export function QuestionStep({ folder, canEdit }: StepProps) {
  const question = contentOf(folder, "question");
  const [editing, setEditing] = useState(false);
  const save = useFolderAction(folder.folder_id, (changed: Question) => saveStep(folder, "question", changed), () => { setLeaveGuard(null); setEditing(false); });
  if (!question && !canEdit) return <p className="muted">Nobody has written the question yet.</p>;
  if (!question || editing) return (
    <>
      {question && <p className="tb-intro">A changed question makes every later step outdated; the agent writes them again.</p>}
      <QuestionForm question={question ?? undefined} save="Save question" busy={save.isPending} error={save.error} onSave={save.mutate}
        onCancel={() => { if (question) setEditing(false); else window.location.hash = "#/research"; }} />
    </>
  );
  return (
    <>
      <p className="rs-question">{question.question}</p>
      <dl className="tb-facts">
        <dt>Companies</dt>
        <dd>{question.companies.map((c) => { const given = question.figures.find((g) => g.company === c); return <div key={c}>{c}<small className="rs-under">{given ? `Figures entered by a person: ${given.source}` : "Figures from its 10-K"}</small></div>; })}</dd>
        {question.plan && <><dt>Plan</dt><dd>{question.plan}</dd></>}
        {question.searches.length > 0 && <><dt>Searches</dt><dd>{question.searches.join(GAP)}</dd></>}
        {question.counter_searches.length > 0 && <><dt>Searches for the opposite</dt><dd>{question.counter_searches.join(GAP)}</dd></>}
        {!!question.filing_words?.length && <><dt>Looked up in annual reports</dt><dd>{question.filing_words.join(GAP)}</dd></>}
      </dl>
      {canEdit && <div className="tb-actions"><button type="button" className="secondary" onClick={() => setEditing(true)}><Icon name="Edit" />Change question</button></div>}
    </>
  );
}
