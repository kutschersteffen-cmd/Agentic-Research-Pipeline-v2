import "../styles/themeLab.css";
import type { ActivityDefinition } from "../types";
import { activatable } from "../lib/activatable";
import { ActivityEditorTable } from "./ActivityEditorTable";

/** A new, empty activity (id from the clock; the server keeps ids as sent). */
const blankActivity = (): ActivityDefinition => ({
  activity_id: `act_${Date.now().toString(36)}`, name: "New activity", in_scope_description: "", out_of_scope_description: "", seed_keywords: [],
});

const codes = (a: ActivityDefinition) => {
  const m = a.standards_mapping;
  return m ? [...m.nace_codes, ...m.naics_codes, ...m.sic_codes].map((c) => c.code).join(", ") : "";
};

/** The activities of a draft as one table (spec research-workbench, slice 6): name, scope, codes, keywords and source, with `Edit`,
 * `Descope` and `Delete` on each row. A click on a row selects it (its details are in the panel). Descoped ids are the page's local state:
 * the activity has no scope flag yet (data gap). The editor of the activity being edited sits under the table, not in it. */
export function ActivityTable({ activities, descoped, selectedId, editingId, onSelect, onEdit, onDescope, onChange }: {
  activities: ActivityDefinition[];
  descoped: ReadonlySet<string>;
  selectedId: string | null;
  editingId: string | null;
  onSelect: (id: string) => void;
  onEdit: (id: string | null) => void;
  onDescope: (id: string) => void;
  onChange: (activities: ActivityDefinition[]) => void;
}) {
  const editing = activities.find((a) => a.activity_id === editingId);
  const stop = (act: () => void) => (e: { stopPropagation: () => void }) => { e.stopPropagation(); act(); };
  return (
    <>
      <div className="tl-scroll">
      <table className="tl-table" aria-label="Activities">
        <thead><tr><th>Activity</th><th><span className="visually-hidden">Actions</span></th><th>Scope</th><th>In scope</th><th>Codes</th><th>Keywords</th><th>Source</th></tr></thead>
        <tbody>
          {activities.map((a) => {
            const out = descoped.has(a.activity_id);
            return (
              <tr key={a.activity_id} data-selected={a.activity_id === selectedId || undefined} className="clickable-row" {...activatable(() => onSelect(a.activity_id))}>
                <td>{a.name}</td>
                <td className="tl-actions">
                  <button type="button" className="secondary" onClick={stop(() => onEdit(a.activity_id === editingId ? null : a.activity_id))}>Edit</button>{" "}
                  <button type="button" className="secondary" onClick={stop(() => onDescope(a.activity_id))}>{out ? "Restore" : "Descope"}</button>{" "}
                  <button type="button" className="secondary" onClick={stop(() => onChange(activities.filter((x) => x.activity_id !== a.activity_id)))}>Delete</button>
                </td>
                <td>{out ? "Out of scope" : "In scope"}</td>
                <td>{a.in_scope_description || "—"}</td>
                <td className="mono">{codes(a) || "—"}</td>
                <td>{a.seed_keywords.join(", ") || "—"}</td>
                <td>{a.source_citation ? `“${a.source_citation.quote.slice(0, 60)}”` : "—"}</td>
              </tr>
            );
          })}
          {activities.length === 0 && <tr><td colSpan={7} className="muted">No activities yet.</td></tr>}
        </tbody>
      </table>
      </div>
      <div className="toolbar">
        <button type="button" onClick={() => { const a = blankActivity(); onChange([...activities, a]); onSelect(a.activity_id); onEdit(a.activity_id); }}>Add activity</button>
      </div>
      {editing && (
        <section aria-label={`Edit ${editing.name}`}>
          <ActivityEditorTable
            activities={[editing]}
            onChange={(next) => {
              if (next.length === 0) { onEdit(null); onChange(activities.filter((x) => x.activity_id !== editing.activity_id)); return; }
              onChange(activities.map((x) => (x.activity_id === editing.activity_id ? next[0] : x)));
            }}
          />
        </section>
      )}
    </>
  );
}
