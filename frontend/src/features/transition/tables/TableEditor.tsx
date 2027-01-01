import { useCallback, useMemo, useState } from "react";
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

/** What is typed and not yet saved, and the table it stands on: another person may store a newer one meanwhile, and the save then says so.
 * `savedAs`: the rev it was stored as; from that one on the table itself says it. */
type Typed = { on: TableView | null; form: Form; savedAs?: number };
const unsaved = (typed: Typed | null, table: TableView | null) => (typed?.savedAs && table && table.rev >= typed.savedAs ? null : typed);

/** One reference table: its name, its rows, its versions and what reads it. `table` null: a new one. */
export function TableEditor({ table, canEdit }: { table: TableView | null; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState<Typed | null>(null);
  const edit = unsaved(typed, table);
  const saved = useMemo((): Typed => ({ on: table, form: table ? formOf((table.draft ?? table.released)!) : EMPTY_FORM }), [table]);
  const { on, form } = edit ?? saved;
  const change = useCallback((next: (form: Form) => Form) => setTyped((t) => { const now = unsaved(t, table) ?? saved; return { on: now.on, form: next(now.form) }; }), [table, saved]);
  const set = (part: Partial<Form>) => change((f) => ({ ...f, ...part }));
  const changeRows = useCallback((next: (rows: TypedRow[]) => TypedRow[]) => change((f) => ({ ...f, rows: next(f.rows) })), [change]);
  const { ask, question, release: leave } = useLeaveQuestion(edit !== null, () => setTyped(null));

  const store = (view: TableView | null) => {
    if (view) queryClient.setQueryData(tableKey(view.table_id), view);
    void queryClient.invalidateQueries({ queryKey: [...tablesKey, "list"] });
  };
  const write = async () => {
    const view = on ? (await tablesApi.saveDraft(on.table_id, on.rev, bodyOf(form)))! : await tablesApi.create(bodyOf(form));
    store(view);
    setTyped((t) => t && { ...t, savedAs: view.rev });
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
    if (edit && table) setTyped(null);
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
          {stale && <button type="button" className="secondary" onClick={() => { setTyped(null); void queryClient.invalidateQueries({ queryKey: tablesKey }); }}>Load it again</button>}
        </div>
      )}
      <div className="rt-facts">
        <label className="field-label">Name<input value={form.name} maxLength={60} readOnly={!canEdit} placeholder="Grid factors" onChange={(e) => set({ name: e.target.value })} /></label>
        <label className="field-label">Key name<input value={form.keyName} maxLength={60} disabled={fixed} placeholder="Country; empty for a single value" onChange={(e) => set({ keyName: e.target.value })} /></label>
        <label className="field-label">Kind of value<Select value={form.kind} options={KINDS} disabled={fixed} onChange={(kind) => set({ kind })} /></label>
        {form.kind === "number" && <label className="field-label">Unit<input value={form.unit} maxLength={60} readOnly={!canEdit} placeholder="None" onChange={(e) => set({ unit: e.target.value })} /></label>}
      </div>
      <Rows key={on?.rev} form={form} readOnly={!canEdit} change={changeRows} />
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
