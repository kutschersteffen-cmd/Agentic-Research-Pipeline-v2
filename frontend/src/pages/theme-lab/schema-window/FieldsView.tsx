import { useState } from "react";
import { Switch } from "../../../components/ui/Switch";
import { ruleIdOf, schemaRules } from "../../../lib/fieldRules";
import type { FieldDefinition } from "../../../types";
import type { Draft, Field } from "./draftApi";
import { typeName } from "./names";
import type { Send } from "./GroupsView";

type Row = { field_id: string; name: string; type: string; meaning: string; on: boolean; rules: number; key?: string; yours?: boolean };

/** All values of the draft, in sections by activity: those that are on and those that are off. */
function rowsOf(view: Draft): { id: string; name: string; rows: Row[] }[] {
  const first = view.groups[0]?.activities ?? [];
  const sections = first.map((a) => ({
    id: a.activity_id, name: a.name,
    rows: [
      ...view.groups.flatMap((g) => g.activities.find((x) => x.activity_id === a.activity_id)?.values ?? []).map((v): Row => ({ ...v })),
      ...(view.own[a.activity_id] ?? []).map((o): Row => ({ ...o, meaning: "", yours: true })),
    ],
  }));
  return view.other.length ? [...sections, { id: "", name: "Other values", rows: view.other.map((o): Row => ({ ...o, meaning: "" })) }] : sections;
}

function Detail({ row, field, fields, onClose }: { row: Row; field: Field | undefined; fields: FieldDefinition[]; onClose: () => void }) {
  const rules = field ? schemaRules(fields).filter((r) => r.field_id === row.field_id || r.reads.includes(row.field_id)) : [];
  return (
    <aside className="sw-detail" aria-label={`Field ${row.name}`}>
      <div className="sw-detail-head"><h3>{row.name}</h3><button type="button" className="secondary" onClick={onClose}>Close field</button></div>
      {!field && <p className="muted">This value is off. {row.meaning} Switch it on to see the exact instruction.</p>}
      {field && (
        <>
          <h4>What counts</h4><p>{field.description}</p>
          <h4>What ARP is told to look for</h4><p>{field.extraction_instructions}</p>
          <h4>Search words</h4><p>{(field.seed_keywords ?? []).join(", ") || "None"}</p>
          <h4>Rules</h4>
          {rules.length ? <ul>{rules.map((r) => <li key={ruleIdOf(r)}>{r.sentence}</li>)}</ul> : <p className="muted">No rules name this value.</p>}
          <h4>As stored</h4><pre className="sw-stored">{JSON.stringify(field, null, 2)}</pre>
        </>
      )}
    </aside>
  );
}

/** One table: On, Field, Type, what ARP is told, Rules. A click on a row opens the field at the side. */
export function FieldsView({ view, shown, disabled, send, own }: {
  view: Draft; shown: (key: string, on: boolean, activity?: string) => boolean; disabled: boolean; send: Send; own: (activityId: string, change: { values: Record<string, boolean> }) => void;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const fields = (view.schema.fields ?? []) as unknown as FieldDefinition[];
  const byId = new Map((view.schema.fields ?? []).map((f) => [f.field_id, f]));
  const sections = rowsOf(view);
  const row = sections.flatMap((s) => s.rows).find((r) => r.field_id === picked);
  const toggle = (activity: string, r: Row, on: boolean) => (r.yours ? own(activity, { values: { [r.field_id]: on } }) : r.key ? send({ activity, values: { [r.key]: on } }) : undefined);
  return (
    <div className="sw-fields" data-open={row ? "" : undefined}>
      <div className="sw-fields-table">
        {sections.map((s) => (
          <table key={s.id || "other"} className="tb-table sw-table" aria-label={s.name}>
            <caption>{s.name}, {s.rows.filter((r) => (r.key ? shown(r.key, r.on, s.id) : r.on)).length} values on</caption>
            <thead><tr><th scope="col">On</th><th scope="col">Field</th><th scope="col">Type</th><th scope="col">What ARP is told to look for</th><th scope="col">Rules</th></tr></thead>
            <tbody>
              {s.rows.map((r) => {
                const on = r.key ? shown(r.key, r.on, s.id) : r.on;
                const field = byId.get(r.field_id);
                return (
                  <tr key={r.field_id} data-off={!on || undefined} aria-selected={picked === r.field_id} tabIndex={0} onClick={() => setPicked(r.field_id)}
                    onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); setPicked(r.field_id); } }}>
                    <td onClick={(e) => e.stopPropagation()}><Switch on={on} label={r.name} disabled={disabled || !s.id} onChange={(v) => toggle(s.id, r, v)} /></td>
                    <td>{r.name}{r.yours && <span className="sw-mark">Yours</span>}</td>
                    <td>{typeName(r.type)}</td>
                    <td className="sw-told"><div className="sw-clamp">{field?.extraction_instructions ?? r.meaning}</div></td>
                    <td>{r.rules || ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ))}
      </div>
      {row && <Detail row={row} field={byId.get(row.field_id)} fields={fields} onClose={() => setPicked(null)} />}
    </div>
  );
}
