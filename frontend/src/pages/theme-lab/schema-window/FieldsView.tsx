import { useState } from "react";
import { Switch } from "../../../components/ui/Switch";
import { SchemaField } from "../../../features/transition/workbench/SchemaField";
import { choosable } from "../../../features/transition/workbench/tables";
import type { Arrival } from "../../../features/transition/workbench/place";
import type { Draft } from "./draftApi";
import { count, typeName } from "./names";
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

const sentencesOf = (text: string) => text.match(/[^.!?]+[.!?]+(\s+|$)|[^.!?]+$/g)?.map((t) => t.trim()) ?? [];

/** The words that every instruction starts with, as whole sentences ("Extract only what the company explicitly states ..."): the table leaves them out. */
function sharedStart(texts: string[]): number {
  const all = texts.map(sentencesOf);
  const first = all[0] ?? [];
  const same = first.findIndex((sentence, i) => all.some((one) => one[i] !== sentence));
  return all.length < 2 ? 0 : same === -1 ? first.length : same;
}

/** One table: On, Field, Type, what ARP is told, Rules. A click on a value that is on opens its field in the window of the Schema Workbench;
 * `opened` is the field another view leads to. */
export function FieldsView({ view, opened, shown, disabled, send, own }: {
  view: Draft; opened: Arrival; shown: (key: string, on: boolean, activity?: string) => boolean; disabled: boolean; send: Send; own: (activityId: string, change: { values: Record<string, boolean> }) => void;
}) {
  const [picked, setPicked] = useState(opened.fieldId ?? null);
  const byId = new Map((view.schema.fields ?? []).map((f) => [f.field_id, f]));
  const sections = rowsOf(view);
  const shared = sharedStart(sections.flatMap((s) => s.rows.map((r) => byId.get(r.field_id)?.extraction_instructions).filter((t): t is string => !!t)));
  const told = (text: string) => sentencesOf(text).slice(shared).join(" ") || text;
  const toggle = (activity: string, r: Row, on: boolean) => (r.yours ? own(activity, { values: { [r.field_id]: on } }) : r.key ? send({ activity, values: { [r.key]: on } }) : undefined);
  return (
    <>
      <div className="sw-fields-table">
        {sections.map((s) => (
          <table key={s.id || "other"} className="tb-table sw-table" aria-label={s.name}>
            <caption>{s.name}, {count(s.rows.filter((r) => (r.key ? shown(r.key, r.on, s.id) : r.on)).length, "value", "values")} on</caption>
            <thead><tr><th scope="col">On</th><th scope="col">Field</th><th scope="col">Type</th><th scope="col">What ARP is told to look for</th><th scope="col">Rules</th></tr></thead>
            <tbody>
              {s.rows.map((r) => {
                const on = r.key ? shown(r.key, r.on, s.id) : r.on;
                const field = byId.get(r.field_id);
                return (
                  <tr key={r.field_id} data-off={!on || undefined} {...(field ? choosable(picked === r.field_id, () => setPicked(r.field_id)) : {})}>
                    <td className="sw-on" onClick={(e) => e.stopPropagation()}><Switch on={on} label={r.name} disabled={disabled || !s.id} onChange={(v) => toggle(s.id, r, v)} /></td>
                    <td className="sw-name">{r.name}{r.yours && <span className="sw-mark">Yours</span>}</td>
                    <td className="sw-type">{typeName(r.type)}</td>
                    <td className="sw-told"><div className="sw-clamp">{field ? told(field.extraction_instructions) : r.meaning}</div></td>
                    <td className="sw-rules">{r.rules || ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ))}
      </div>
      {picked && <SchemaField schemaId={view.schema.schema_id!} fieldId={picked} edit={opened.edit && picked === opened.fieldId} onClose={() => setPicked(null)} />}
    </>
  );
}
