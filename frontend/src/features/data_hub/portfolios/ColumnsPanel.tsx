import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { EXTRA_COLUMNS } from "./facts";
import { holdingsViewsQuery, saveHoldingsView } from "./queries";
import { Icon } from "../../../components/Icon";
import { failedLine } from "../../../lib/storing";

const READY_MADE = [
  { id: "standard", name: "Standard", columns: [] },
  { id: "pillars", name: "ESG pillars", columns: ["esg_e", "esg_s", "esg_g"] },
  { id: "fossil", name: "Fossil revenue", columns: ["coal", "oil_gas", "green"] },
];

/** Extra columns for the holdings, and saved sets of them. */
export function ColumnsPanel({ columns, onChange, onClose }: { columns: string[]; onChange: (columns: string[]) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const queryClient = useQueryClient();
  const saved = useQuery(holdingsViewsQuery).data ?? [];
  const save = useMutation({
    mutationFn: async () => {
      await saveHoldingsView({ id: saved.find((v) => v.name === name.trim())?.id ?? crypto.randomUUID(), name: name.trim(), columns });
      await queryClient.invalidateQueries({ queryKey: holdingsViewsQuery.queryKey });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const pressed = (view: string[]) => view.length === columns.length && view.every((id) => columns.includes(id));
  return (
    <SidePanel title="Columns and views" tab="Columns" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit}>
        <h3>Saved views</h3>
        <div className="pf-choices" role="group" aria-label="Saved views">
          {[...READY_MADE, ...saved].map((view) => (
            <button key={view.id} type="button" className="wg-button" aria-pressed={pressed(view.columns)} onClick={() => onChange(view.columns)}>{view.name}</button>
          ))}
        </div>
        <h3>Extra columns</h3>
        {EXTRA_COLUMNS.map(({ id, label }) => (
          <label className="pf-check" key={id}>
            <input type="checkbox" checked={columns.includes(id)} onChange={(e) => onChange(e.target.checked ? [...columns, id] : columns.filter((c) => c !== id))} />
            {label}
          </label>
        ))}
        <label className="wg-field">Save these columns as a view
          <input type="text" placeholder="Name" value={name} maxLength={200} onChange={(e) => { setName(e.target.value); save.reset(); }} />
        </label>
        <button type="submit" className="wg-done" disabled={!name.trim() || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save view</button>
        {save.isSuccess && <p role="status">View saved. Everybody finds it here.</p>}
        {save.isError && <p className="error-text" role="alert">{failedLine(save.error, (e) => `The view was not saved. ${detailOf(e)}`)}</p>}
      </form>
    </SidePanel>
  );
}
