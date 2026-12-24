import { useRef, useState } from "react";
import { blankRule, RuleEditor } from "./RuleEditor";
import { randomId } from "../lib/randomId";
import { ruleSentence } from "../lib/ruleSentence";
import type { DataPointSchema, FieldRule } from "../types";
import { Icon } from "./Icon";

interface Props {
  schema: DataPointSchema;
  onChange: (next: DataPointSchema) => void;
  /** Read only: the rules show, but cannot be added, edited or dropped. */
  disabled?: boolean;
  /** Without the buttons that change a rule: for a person who may only view. */
  viewOnly?: boolean;
}
interface Item { fieldId: string; rule: FieldRule }

/** The typed rules of a schema: by checked field in schema order, then the order they arrived or were added in. */
export function RulesList({ schema, onChange, disabled, viewOnly }: Props) {
  const [editing, setEditing] = useState<string | null>(null);
  // Arrival order by rule_id: the first render's rules, then each id as it first shows up.
  const arrived = useRef<string[]>([]);
  const pos = (id: string) => schema.fields.findIndex((f) => f.field_id === id);
  const unsorted: Item[] = schema.fields.flatMap((f) => (f.rules ?? []).map((rule) => ({ fieldId: f.field_id, rule })));
  for (const x of unsorted) if (!arrived.current.includes(x.rule.rule_id)) arrived.current.push(x.rule.rule_id);
  const seq = (x: Item) => arrived.current.indexOf(x.rule.rule_id);
  const items = unsorted.sort((a, b) => pos(a.fieldId) - pos(b.fieldId) || seq(a) - seq(b));

  const change = (fieldId: string, edit: (rules: FieldRule[]) => FieldRule[]) => {
    setEditing(null);
    onChange({
      ...schema,
      fields: schema.fields.map((f) => {
        if (f.field_id !== fieldId) return f;
        const rules = edit(f.rules ?? []);
        // The server refuses a mark whose rule is gone.
        const marks = f.during_extraction?.filter((key) => !key.startsWith("rule:") || rules.some((r) => key === `rule:${r.rule_id}`));
        return { ...f, rules, ...(marks && { during_extraction: marks }) };
      }),
    });
  };

  return (
    <div className="rules">
      <h3>Rules</h3>
      {!items.length && editing !== "new" && <p className="help-text">No rules yet. A rule only flags an answer for review; it never changes it.</p>}
      <ul className="rules-list" aria-label="Rules">
        {items.map((x) => (
          <li key={x.rule.rule_id} className="rules-item">
            {editing === x.rule.rule_id && x.rule.kind !== "formula" ? (
              <RuleEditor
                fields={schema.fields} fieldId={x.fieldId} rule={x.rule} onCancel={() => setEditing(null)}
                onSave={(_, rule) => change(x.fieldId, (r) => r.map((y) => (y === x.rule ? rule : y)))}
              />
            ) : (
              <>
                <div className="rules-top">
                  <span className="rules-kind">{x.rule.kind}</span>
                  <span className="rules-actions">
                    <span className="rules-accepted">Accepted</span>
                    {!viewOnly && x.rule.kind !== "formula" && <button type="button" className="secondary" disabled={disabled} onClick={() => setEditing(x.rule.rule_id)}><Icon name="Edit" />Edit</button>}
                    {!viewOnly && <button type="button" className="secondary" disabled={disabled} onClick={() => change(x.fieldId, (r) => r.filter((y) => y !== x.rule))}>Drop</button>}
                  </span>
                </div>
                <p className="rules-sentence">{ruleSentence(x.rule, x.fieldId, schema.fields)}</p>
                {x.rule.kind === "formula" && <p className="help-text">This rule can be read and dropped here, not changed.</p>}
              </>
            )}
          </li>
        ))}
        {editing === "new" && (
          <li className="rules-item">
            <RuleEditor
              fields={schema.fields} fieldId={null} rule={blankRule("threshold", `rule_${randomId()}`)} onCancel={() => setEditing(null)}
              onSave={(fieldId, rule) => change(fieldId, (r) => [...r, rule])}
            />
          </li>
        )}
      </ul>
      {!viewOnly && (
        <div className="toolbar">
          <button type="button" className="secondary" onClick={() => setEditing("new")} disabled={disabled || editing === "new" || !schema.fields.length}>+ Add a rule</button>
        </div>
      )}
    </div>
  );
}
