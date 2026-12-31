import { Icon } from "../../components/Icon";
import { ListWindow } from "../theme-builder/parts";
import type { Answer, ReviewChange } from "./reviewApi";
import { CHANGE_WORDS, answerText, causeText, levelText, suggestionText } from "./reviewWords";

/** The changes of a review, one row each. `onDecide` is missing where nothing can be decided any more: an approved review, or one that waits for approval. */
export function ChangesTable({ changes, busy, onDecide, onOpen }: {
  changes: ReviewChange[]; busy: boolean; onDecide?: (id: string, answer: Answer | null) => void; onOpen: (c: ReviewChange) => void;
}) {
  return (
    <ListWindow rows={changes} name={(c) => c.name} find="Find a company">{(found) => (
      <table className="tb-table tl-changes phone-rows" aria-label="Changes">
        <thead><tr><th>Company</th><th>Change</th><th>Last list</th><th>Now</th><th>Cause</th><th>Suggestion</th><th className="tb-w-actions"><span className="visually-hidden">Decision</span></th></tr></thead>
        <tbody>
          {found.map((c) => {
            const word = answerText(c);
            return (
              <tr key={c.company_id}>
                <td className="tb-company" data-name>
                  <button type="button" className="tb-link" onClick={() => onOpen(c)}>{c.name}</button>
                  <small>{c.reason}</small>
                </td>
                <td data-label="Change">{CHANGE_WORDS[c.change]}</td>
                <td data-label="Last list">{levelText(c.before)}</td>
                <td data-label="Now">{levelText(c.after)}</td>
                <td data-label="Cause">{causeText(c)}</td>
                <td data-label="Suggestion">{suggestionText(c)}</td>
                <td data-do className="tl-decide"><div className="tl-btns">
                  {word && <span>{word}</span>}
                  {onDecide && !c.automatic && (word
                    ? <button type="button" className="secondary" disabled={busy} aria-label={`Undo for ${c.name}`} onClick={() => onDecide(c.company_id, null)}><Icon name="Undo" />Undo</button>
                    : <>
                      <button type="button" disabled={busy} aria-label={`Accept the change of ${c.name}`} onClick={() => onDecide(c.company_id, "accept")}>Accept</button>
                      <button type="button" className="secondary" disabled={busy} aria-label={`${c.change === "joins" ? "Leave out" : "Keep as before"}: ${c.name}`} onClick={() => onDecide(c.company_id, "keep")}>{c.change === "joins" ? "Leave out" : "Keep as before"}</button>
                    </>)}
                </div></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    )}</ListWindow>
  );
}
