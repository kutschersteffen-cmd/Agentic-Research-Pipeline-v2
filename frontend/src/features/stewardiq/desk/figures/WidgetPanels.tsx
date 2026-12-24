import { useState, type FormEvent } from "react";
import { ChartTypes, WidthSwitch } from "../../../../components/charts/widget/EditWidgetPanel";
import { whyNot } from "../../../../components/charts/widget/figure";
import { ShowSwitch } from "../../../../components/charts/widget/Widget";
import { detailOf } from "../../../../lib/board";
import { FileItems } from "../../voting/FileItems";
import type { FileFormat } from "../../voting/files";
import { Menu } from "../../voting/Menu";
import { useDashboardChange, useTargetChange } from "./api";
import { KINDS, contentOf, type Figures, type Kind, type Shown } from "./content";
import { READY_MADE, stored, type Board, type BoardWidget, type Place } from "./useDraft";
import { Icon } from "../../../../components/Icon";

/** The right panel of a board: add a widget, change one, save the dashboard. */

export function AddPanel({ widgets, onAdd }: { widgets: BoardWidget[]; onAdd: (kind: Kind) => void }) {
  const there = new Set(widgets.map((w) => w.kind));
  return (
    <ul className="fg-kinds">
      {(Object.keys(KINDS) as Kind[]).map((kind) => (
        <li key={kind}>
          <span>{KINDS[kind].title}{there.has(kind) && <small>Shown</small>}</span>
          <button type="button" className="wg-button" aria-label={`Add ${KINDS[kind].title}`} onClick={() => onAdd(kind)}><Icon name="Add" />Add</button>
        </li>
      ))}
    </ul>
  );
}

export function EditPanel({ widget: w, shown, mayChange, onChange, onMove, onRemove, onDone, save }: {
  widget: BoardWidget; shown: Shown; /** May change the target path, which everyone sees. */ mayChange: boolean; onChange: (change: Partial<BoardWidget>) => void;
  onMove: { earlier: (() => void) | null; later: (() => void) | null }; onRemove: () => void; onDone: () => void; save: ((format: FileFormat) => void) | null;
}) {
  const offer = w.kind === "key_figures" ? null : contentOf(w.kind, shown).offer;
  return (
    <div className="wg-edit">
      {offer && <ChartTypes chosen={w.table ? null : w.chart} whyNot={(type) => whyNot(type, offer)} onPick={(chart) => onChange({ chart, table: false })} />}
      {w.kind === "emissions" && mayChange && <TargetForm key={shown.years[0].version} figures={shown.years[0]} />}
      {offer && <div className="wg-field">Show as<ShowSwitch show={w.table ? "table" : "chart"} onShow={(show) => onChange({ table: show === "table" })} /></div>}
      {offer && <WidthSwitch width={w.size} widths={[2, 3, 4, 6]} onChange={(size) => onChange({ size })} />}
      <div className="wg-field">Position
        <span className="wg-actions">
          <button type="button" className="wg-button" disabled={!onMove.earlier} onClick={() => onMove.earlier?.()}>Earlier</button>
          <button type="button" className="wg-button" disabled={!onMove.later} onClick={() => onMove.later?.()}>Later</button>
        </span>
      </div>
      <label className="wg-field">Title<input type="text" value={w.title} maxLength={120} onChange={(e) => onChange({ title: e.target.value })} /></label>
      <div className="wg-actions">
        <button type="button" className="wg-done" onClick={onDone}>Done</button>
        <Menu className="wg-button" icon="Download" label="Export widget">{(close) => <FileItems save={save} close={close} />}</Menu>
        <button type="button" className="wg-button" onClick={onRemove}><Icon name="Remove" />Remove widget</button>
      </div>
    </div>
  );
}

const QUARTERS = ["March", "June", "September", "December"];

/** Why the four numbers cannot be stored, or null. */
function wrongTarget(numbers: number[]): string | null {
  if (numbers.some((n) => !(n >= 0 && n <= 100))) return "Each number is between 0 and 100.";
  return numbers.some((n, i) => i > 0 && n < numbers[i - 1]) ? "Each number is at least the one before." : null;
}

function TargetForm({ figures: { year, version, target } }: { figures: Figures }) {
  const [typed, setTyped] = useState(() => QUARTERS.map((_, i) => String(target?.[i] ?? "")));
  const change = useTargetChange(year);
  const numbers = typed.map((t) => (t.trim() ? Number(t) : NaN));
  const same = target !== null && numbers.every((n, i) => n === target[i]);
  const wrong = typed.every((t) => t.trim()) ? wrongTarget(numbers) : null;
  const submit = (e: FormEvent) => { e.preventDefault(); change.mutate({ target: numbers, version }); };
  return (
    <form className="fg-target" onSubmit={submit}>
      <fieldset>
        <legend>{`Target ${year} at the end of, in %`}</legend>
        {QUARTERS.map((name, i) => (
          <label key={name} className="wg-field">{name}
            <input type="number" min={0} max={100} step="any" value={typed[i]} onChange={(e) => { setTyped(typed.with(i, e.target.value)); change.reset(); }} />
          </label>
        ))}
      </fieldset>
      {(wrong || change.isError) && <p className="error-text" role="alert">{wrong ?? detailOf(change.error)}</p>}
      <button type="submit" className="wg-button" disabled={same || !!wrong || numbers.some(Number.isNaN) || change.isPending} aria-busy={change.isPending}><Icon name="Save" />Save target for everyone</button>
    </form>
  );
}

/** Saves the open dashboard. An own one that keeps its name is replaced, any other name makes a new one. */
export function SavePanel({ place, board, onDone }: { place: Place; board: Board; onDone: (text: string) => void }) {
  const draft = board.draft!;
  const [name, setName] = useState(draft.own?.title ?? "");
  const [removing, setRemoving] = useState(false);
  const change = useDashboardChange();
  const title = name.trim();
  const same = (other: string) => other.trim().toLowerCase() === title.toLowerCase();
  const kept = draft.own && same(draft.own.title) ? draft.own : undefined;
  const taken = Object.keys(READY_MADE[place]).some(same) || board.own.some((d) => d.id !== kept?.id && same(d.title));
  const wrong = taken ? "A dashboard with this name exists." : draft.widgets.some((w) => !w.title.trim()) ? "Every widget needs a title." : null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    change.mutate({ kind: "save", title, widgets: draft.widgets.map(stored), of: kept }, { onSuccess: (saved) => { board.saved(saved!); onDone("Dashboard saved."); } });
  };
  const remove = () => change.mutate({ kind: "remove", id: draft.own!.id }, { onSuccess: () => { board.open(board.first); onDone("Dashboard removed."); } });
  return (
    <form className="wg-edit" onSubmit={submit}>
      <label className="wg-field">Name<input type="text" value={name} maxLength={120} required onChange={(e) => { setName(e.target.value); change.reset(); }} /></label>
      <p className="muted">Everyone sees saved dashboards. The ready-made ones stay as they are.</p>
      {(wrong || change.isError) && <p className="error-text" role="alert">{wrong ?? detailOf(change.error)}</p>}
      <button type="submit" className="wg-done" disabled={!title || !!wrong || change.isPending} aria-busy={change.isPending}><Icon name="Save" />Save dashboard</button>
      {draft.own && !removing && <button type="button" className="wg-button" onClick={() => setRemoving(true)}><Icon name="Remove" />Remove this dashboard</button>}
      {draft.own && removing && (
        <>
          <p>{`Remove “${draft.own.title}” for everyone?`}</p>
          <span className="wg-actions">
            <button type="button" className="wg-button" disabled={change.isPending} onClick={remove}><Icon name="Remove" />Remove</button>
            <button type="button" className="wg-button" onClick={() => setRemoving(false)}>Keep</button>
          </span>
        </>
      )}
    </form>
  );
}
