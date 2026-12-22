import { useRef, useState } from "react";
import { api } from "../../../api/client";
import { ruleMarkers, RulesList } from "../../../components/RulesList";
import { apiMessage } from "../../../lib/apiError";
import { ruleInputs, sameRule } from "../../../lib/ruleSentence";
import type { DataPointSchema, RuleSuggestion } from "../../../types";

/** The rules of a schema being edited: suggested by the model, accepted, changed or dropped by the user. Waiting suggestions
 * block saving; dropped ones are not suggested again while the draft is open. */
export function useSchemaRules(draft: DataPointSchema | null, setDraft: (s: DataPointSchema) => void, busy: boolean) {
  const [waiting, setWaiting] = useState<RuleSuggestion[]>([]);
  const [dropped, setDropped] = useState<RuleSuggestion[]>([]);
  const [suggesting, setSuggesting] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(draft); // an answer applies to the fields as they are then
  latest.current = draft;

  const reset = () => {
    setWaiting([]);
    setDropped([]);
    setError("");
  };
  /** New suggestions replace the waiting ones, minus any matching an accepted rule or a dropped one. */
  async function suggest(s: DataPointSchema) {
    setSuggesting(true);
    setError("");
    try {
      const res = await api.suggestRules(s);
      const now = latest.current;
      if (!now || now.schema_id !== s.schema_id) return; // closed, or another draft replaced the fields these rules name
      const known = [
        ...now.fields.flatMap((f) => (f.rules ?? []).map((rule) => ({ fieldId: f.field_id, rule }))),
        ...dropped.map((d) => ({ fieldId: d.field_id, rule: d.rule })),
      ];
      const helpers = res.helper_fields ?? [];
      setWaiting(
        (res.rules ?? [])
          .filter((r) => !known.some((k) => sameRule(k, { fieldId: r.field_id, rule: r.rule })))
          .map((r) => ({ ...r, helper_fields: helpers.filter((h) => h.field_id === r.field_id || ruleInputs(r.rule).includes(h.field_id)) })),
      );
    } catch (err) {
      setError(`Rule suggestions failed: ${apiMessage(err)}`);
    } finally {
      setSuggesting(false);
    }
  }
  /** A field marker's target: the field's first rule, else the first rule that reads it. */
  function showRules(fieldId: string) {
    const list = document.getElementById("defs-rules");
    const fid = CSS.escape(fieldId);
    const el = list?.querySelector<HTMLElement>(`[data-field="${fid}"]`) ?? list?.querySelector<HTMLElement>(`[data-reads~="${fid}"]`);
    el?.scrollIntoView({ block: "center" });
    el?.focus({ preventScroll: true });
  }

  const list = draft && (
    <div id="defs-rules">
      <RulesList
        schema={draft}
        waiting={waiting}
        busy={busy || suggesting}
        onSuggestAgain={() => void suggest(draft)}
        onChange={(n) => {
          setDraft(n.schema);
          setWaiting(n.waiting);
          setDropped([...dropped, ...n.dropped]);
        }}
      />
      {suggesting && <p className="muted" role="status">Suggesting rules…</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
  return { list, reset, suggest, showRules, waiting: waiting.length, suggesting, markers: draft ? ruleMarkers(draft, waiting) : undefined };
}
