import { useState } from "react";
import { api } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { openSuggestions, ruleSentence } from "../../../lib/ruleSentence";
import type { DataPointSchema, FieldDefinition, RuleSuggestion } from "../../../types";

/** Rules ARP suggests for the schema as it is now. A dropped one is not suggested again until the page is left. */
export function useSuggestions(latest: DataPointSchema) {
  const [waiting, setWaiting] = useState<RuleSuggestion[] | null>(null);
  const [dropped, setDropped] = useState<RuleSuggestion[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const take = (s: RuleSuggestion) => setWaiting((all) => all?.filter((x) => x !== s) ?? null);
  const ask = async () => {
    setRunning(true);
    setError(null);
    try {
      setWaiting(openSuggestions(await api.suggestRules(latest), latest.fields, dropped));
    } catch (err) {
      setError(`Rule suggestions failed: ${apiMessage(err)}`);
    } finally {
      setRunning(false);
    }
  };
  return { waiting, running, error, ask: () => void ask(), take, drop: (s: RuleSuggestion) => { take(s); setDropped([...dropped, s]); } };
}

export function Suggestions({ fields, found, busy, onAdd }: {
  fields: FieldDefinition[]; found: ReturnType<typeof useSuggestions>; busy: boolean; onAdd: (s: RuleSuggestion) => void;
}) {
  const { waiting, running, error, drop } = found;
  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (running) return <p className="swb-line loading" role="status" data-tone="working">ARP looks for rules…</p>;
  if (!waiting) return null;
  if (!waiting.length) return <p className="swb-line" role="status">No more rules to suggest.</p>;
  return (
    <div className="wb-scroll swb-fields swb-suggested" role="region" aria-label="Suggested rules" tabIndex={0}>
      <table className="plain-table" aria-label="Suggested rules">
        <thead><tr><th scope="col">Suggested rule</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
        <tbody>
          {waiting.map((s) => (
            <tr key={s.rule.rule_id}>
              <td>{ruleSentence(s.rule, s.field_id, [...fields, ...s.helper_fields])}</td>
              <td>
                <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => onAdd(s)}>Add</button>
                <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => drop(s)}>Drop</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
