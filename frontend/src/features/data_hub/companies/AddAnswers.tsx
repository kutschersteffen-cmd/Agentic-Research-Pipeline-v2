import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { addAnswers } from "./api";
import { useStewardshipChanged } from "./companyQueries";
import type { Contact } from "./stewardshipPage";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

/** `Add answers later` (spec engagement-desk, slice 5): only the questions of a contact that have no answer yet. */
export function AddAnswers({ companyId, contact, onDone }: { companyId: string; contact: Contact; onDone: () => void }) {
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const changed = useStewardshipChanged(companyId);
  const given = Object.entries(answers).filter(([, answer]) => answer.trim()).map(([index, answer]) => ({ index: Number(index), answer }));
  const save = useMutation({ mutationFn: () => addAnswers(companyId, contact.contact_id, given), onSuccess: async () => { await changed(); onDone(); } });
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      {contact.points.map((p, index) => !p.answer && (
        <label key={index} className="field-label">{p.question}<textarea rows={3} value={answers[index] ?? ""} onChange={(e) => setAnswers({ ...answers, [index]: e.target.value })} /></label>
      ))}
      {save.isError && <p className="error-text" role="alert">{apiMessage(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={given.length === 0 || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}
