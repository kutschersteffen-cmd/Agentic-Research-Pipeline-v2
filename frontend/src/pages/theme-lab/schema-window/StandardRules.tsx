import { useConfirm } from "../../../lib/useConfirm";
import { errorDetail } from "../../../lib/themeLayers";
import type { ThemeRef } from "../../theme-builder/address";
import { useValues } from "../values/valuesApi";
import { useAddStandard, type Draft } from "./draftApi";

const count = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** What a schema from before lacks: the standard rules of level 2, and the words that say whose number a value is. One button adds them; if values were
 * read already it says first that they are read again with the next reading. */
export function StandardRules({ theme, draft, disabled, onSaid }: { theme: ThemeRef; draft: Draft; disabled: boolean; onSaid: (text: string) => void }) {
  const add = useAddStandard(theme);
  const values = useValues(theme);
  const { ask, dialog } = useConfirm();
  const rules = draft.standard_missing;
  const unsaid = draft.template_missing.length;
  if (rules === 0 && unsaid === 0) return null;
  const read = new Set(values.data?.rows.map((r) => r.company_id)).size;
  const parts = [
    rules > 0 ? `${count(rules, "standard rule is", "standard rules are")} not in this schema.` : "",
    unsaid > 0 ? `${count(unsaid, "value does", "values do")} not say yet whose number ${unsaid === 1 ? "it is" : "they are"}.` : "",
  ].filter(Boolean);
  const run = () => add.mutate(undefined, { onSuccess: (done) => onSaid(`${count(done.added, "rule", "rules")} added.`) });
  return (
    <div className="sw-standard" role="group" aria-label="Standard rules">
      <p>{parts.join(" ")}</p>
      {!disabled && (
        <button type="button" className="secondary" disabled={add.isPending || values.isPending} aria-busy={add.isPending}
          onClick={() => (read > 0 ? ask({ title: "Add them?", text: `The values of ${count(read, "company", "companies")} will be read again with the next reading.`, yes: "Add them", no: "Cancel" }, run) : run())}>Add them</button>
      )}
      {add.isError && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
      {dialog}
    </div>
  );
}
