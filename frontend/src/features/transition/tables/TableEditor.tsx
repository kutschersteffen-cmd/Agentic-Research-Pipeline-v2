import { useCallback, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { HoldButton } from "../../../components/ui/HoldButton";
import { Select } from "../../../components/ui/Select";
import { errorDetail } from "../../../lib/barrier";
import { when } from "../../../lib/runs";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { Rows } from "./Rows";
import { bodyOf, EMPTY_FORM, formOf, tableHref, tableKey, tablesApi, tablesKey, type Form, type TableView, type TypedRow } from "./tables";

const KINDS = [{ value: "number" as const, label: "Number" }, { value: "text" as const, label: "Text" }];

function stateOf(table: TableView | null): string {
  if (!table) return "New table, not saved yet";
  const version = table.versions.length;
  if (!table.draft) return `Released, version ${version}`;
  return version ? `Draft of version ${version + 1}. Formulas still read version ${version}.` : "Draft of version 1. Formulas can read it once it is released.";
}

/** One reference table: its name, its rows, its versions and what reads it. `table` null: a new one. */
export function TableEditor({ table, canEdit }: { table: TableView | null; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const saved = table ? formOf((table.draft ?? table.released)!) : EMPTY_FORM;
  const [edit, setEdit] = useState<Form | null>(null); // what is typed and not yet saved
  const form = edit ?? saved;
  const set = (part: Partial<Form>) => setEdit({ ...form, ...part });
  const [start] = useState(saved); // rows typed first stand on what the page opened with; a save opens it anew
  const changeRows = useCallback((next: (rows: TypedRow[]) => TypedRow[]) => setEdit((e) => ({ ...(e ?? start), rows: next((e ?? start).rows) })), [start]);
  const { ask, question, release: leave } = useLeaveQuestion(edit !== null, () => setEdit(null));

  const store = (view: TableView | null) => {
    if (view) queryClient.setQueryData(tableKey(view.table_id), view);
    void queryClient.invalidateQueries({ queryKey: [...tablesKey, "list"] });
  };
  const write = async () => {
    const view = table ? (await tablesApi.saveDraft(table.table_id, table.rev, bodyOf(form)))! : await tablesApi.create(bodyOf(form));
    store(view);
    return view;
  };
  const open = (id: string | null) => { leave(); window.location.hash = id ? tableHref(id) : "#/transition/tables"; };
  const save = useMutation({ mutationFn: write, onSuccess: (view) => { if (!table) open(view.table_id); } });
  const release = useMutation({
    mutationFn: async () => { const view = edit ? await write() : table!; return tablesApi.release(view.table_id, view.rev); },
    onSuccess: store,
  });
  const discard = useMutation({
    mutationFn: () => tablesApi.saveDraft(table!.table_id, table!.rev, null),
    onSuccess: (view) => { store(view); if (!view) open(null); },
  });
  /** First what is typed and not saved; then, after a question, the saved draft. */
  const drop = () => {
    save.reset();
    release.reset();
    if (edit && table) setEdit(null);
    else if (table) ask(() => discard.mutate());
    else open(null);
  };
  const busy = save.isPending || release.isPending || discard.isPending;
  const failed = [save, release, discard].find((m) => m.isError)?.error;
  const stale = failed && /Someone else/.test(errorDetail(failed));
  const fixed = !canEdit || !!table?.released;

  return (
    <section className="rt-table" aria-label={form.name || "New table"}>
      <div className="page-sub">
        <div>
          <h2 className="rt-title">{table ? (table.draft ?? table.released)!.name : "New table"}</h2>
          <p className="page-what" role="status">{stateOf(table)}</p>
        </div>
        {canEdit && (
          <div className="scr-actions">
            <button type="button" className="secondary" disabled={busy || (!edit && !table?.draft)} onClick={drop}>Discard</button>
            <button type="button" className="secondary" disabled={busy || !edit} aria-busy={save.isPending} onClick={() => save.mutate()}>Save draft</button>
            <HoldButton disabled={busy || !table || (!edit && !table.draft)} aria-busy={release.isPending} onHold={() => release.mutate()}>Release</HoldButton>
          </div>
        )}
      </div>
      {failed && (
        <div className="rt-line" role="alert">
          <p className="error-text">{errorDetail(failed)}</p>
          {stale && <button type="button" className="secondary" onClick={() => { setEdit(null); void queryClient.invalidateQueries({ queryKey: tablesKey }); }}>Load it again</button>}
        </div>
      )}
      <div className="rt-facts">
        <label className="field-label">Name<input value={form.name} maxLength={60} readOnly={!canEdit} placeholder="Grid factors" onChange={(e) => set({ name: e.target.value })} /></label>
        <label className="field-label">Key name<input value={form.keyName} maxLength={60} disabled={fixed} placeholder="Country; empty for a single value" onChange={(e) => set({ keyName: e.target.value })} /></label>
        <label className="field-label">Kind of value<Select value={form.kind} options={KINDS} disabled={fixed} onChange={(kind) => set({ kind })} /></label>
        {form.kind === "number" && <label className="field-label">Unit<input value={form.unit} maxLength={60} readOnly={!canEdit} placeholder="None" onChange={(e) => set({ unit: e.target.value })} /></label>}
      </div>
      <Rows form={form} readOnly={!canEdit} change={changeRows} />
      {table && (
        <>
          <h3 className="rt-head">Used by</h3>
          <p className="muted">{table.used_by.length ? table.used_by.join(", ") : "No released formula reads it yet."}</p>
          <h3 className="rt-head">Versions</h3>
          {table.versions.length === 0 ? <p className="muted">None is released yet.</p> : (
            <div className="scroll-box rt-versions">
              <table>
                <thead><tr><th scope="col">Version</th><th scope="col">Released</th><th scope="col">Rows</th></tr></thead>
                <tbody>{[...table.versions].reverse().map((v) => <tr key={v.version}><td>{v.version}</td><td>{v.released_by}, {when(v.released_at)}</td><td>{v.body.rows.length.toLocaleString("en-US")}</td></tr>)}</tbody>
              </table>
            </div>
          )}
        </>
      )}
      {question}
    </section>
  );
}
