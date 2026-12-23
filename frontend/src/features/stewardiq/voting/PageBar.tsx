import { useState, type ReactNode } from "react";
import { PALETTES, type PaletteName } from "../../../components/charts/palettes";
import { Modal } from "../../../components/Modal";
import { downloadFile } from "../../../api/client";
import { apiMessage } from "../../../lib/apiError";
import { votingApi } from "./api";
import type { FileFormat } from "./files";
import type { Filters } from "./filters";
import { READY_MADE, type Page } from "./layouts";
import { Caret, Menu, MenuItem } from "./Menu";
import { FileItems } from "./PageWidget";
import { EMPTY, MOST_WIDGETS, nameTaken, proposedName, type Draft, type Layout } from "./useLayout";
import type { ChartStyle } from "./useChartStyle";

type Asked = { text: string; go: () => void } | null;

/** One bar on every page: the layout, `Save`, `Style`, `Export` and `+ Add widget`. */
export function PageBar({ lead, page, layout, draft, filters, style, onStyle, onAdd, onFile, onSay }: {
  /** Stands first in the bar. */
  lead?: ReactNode; page: Page; layout: Layout; draft: Draft; filters: Filters; style: ChartStyle; onStyle: (style: ChartStyle) => void; onAdd: () => void; /** Makes a file of all widgets; null while one is being made. */ onFile: ((format: FileFormat) => void) | null; onSay: (text: string, lasting?: boolean) => void;
}) {
  const [leaving, setLeaving] = useState<Asked>(null);
  const [deleting, setDeleting] = useState(false);
  const leave = (go: () => void) => (draft.edited && draft.widgets.length ? setLeaving({ text: `Your changes to “${draft.title}” are not saved yet.`, go }) : go());
  const failed = (e: Error) => onSay(apiMessage(e));
  const file = (path: "export" | "report", format: "csv" | "xlsx", name: string) => {
    onSay("The file is being made. All votes take about half a minute.", true);
    downloadFile(votingApi.fileUrl(path, format, filters), name).then(() => onSay("The file is saved."), failed);
  };
  return (
    <div className="va-bar">
      {lead}
      <Menu className="va-button va-wide" name={`Layout: ${draft.title}`} label={<><b>{draft.title}</b>{draft.edited && <small>edited</small>}<Caret /></>}>
        {(close) => {
          const open = (key: string) => { close(); leave(() => layout.open(key)); };
          return (
            <>
              <p>Ready-made layouts</p>
              {Object.keys(READY_MADE[page]).map((name) => <MenuItem key={name} on={!draft.own && draft.key === name} onClick={() => open(name)}>{name}</MenuItem>)}
              <p>Own layouts, shared with everyone</p>
              {layout.own.map((o) => <MenuItem key={o.id} on={draft.own === o.id} onClick={() => open(o.id)}>{o.title}</MenuItem>)}
              {!layout.own.length && <p>None saved yet. Use Save.</p>}
              <hr />
              {page === "company" && <p>A layout applies to every company.</p>}
              <MenuItem onClick={() => open(EMPTY)}>New empty</MenuItem>
              {draft.own && <MenuItem onClick={() => { close(); setDeleting(true); }}>Delete this layout</MenuItem>}
            </>
          );
        }}
      </Menu>
      <Menu label="Save">{(close) => <SaveForm page={page} layout={layout} draft={draft} onSaved={() => { close(); onSay("Saved. Open it again from the layout menu."); }} />}</Menu>
      <span className="va-space" />
      <Menu label="Style" align="right">
        {() => (
          <>
            <p>Chart colours</p>
            {(Object.keys(PALETTES) as PaletteName[]).map((name) => (
              <MenuItem key={name} on={style.palette === name} onClick={() => onStyle({ ...style, palette: name })}>
                <span className="va-colors" aria-hidden="true">{PALETTES[name].slice(0, 3).map((color) => <i key={color} style={{ background: color }} />)}</span>{name}
              </MenuItem>
            ))}
            <hr />
            <label className="va-check"><input type="checkbox" checked={style.values} onChange={(e) => onStyle({ ...style, values: e.target.checked })} />Show values on charts</label>
          </>
        )}
      </Menu>
      <Menu label={page === "company" ? "Export report" : "Export"} align="right">
        {(close) => (
          <>
            <p>{page === "company" ? "The whole page" : "All widgets of the page"}</p>
            <FileItems save={onFile} close={close} />
            <hr />
            <p>Every vote of the selection</p>
            <MenuItem onClick={() => { close(); file("report", "xlsx", "Vote lines.xlsx"); }}>Vote lines (Excel)</MenuItem>
            <MenuItem onClick={() => { close(); file("export", "csv", "Vote lines.csv"); }}>Vote lines (CSV)</MenuItem>
          </>
        )}
      </Menu>
      <button type="button" className="va-button va-main" disabled={draft.widgets.length >= MOST_WIDGETS} title={draft.widgets.length >= MOST_WIDGETS ? `A layout holds at most ${MOST_WIDGETS} widgets.` : undefined} onClick={onAdd}>+ Add widget</button>
      {leaving && <Ask title="Open without saving?" text={leaving.text} yes="Open without saving" onYes={leaving.go} onClose={() => setLeaving(null)} />}
      {deleting && (
        <Ask title="Delete layout?" text={`“${draft.title}” is removed for everyone. The votes themselves are not touched.`} yes="Delete"
          onYes={() => { layout.removeOwn().then(() => onSay("Layout deleted."), failed); }} onClose={() => setDeleting(false)} />
      )}
    </div>
  );
}

/** A question with `Cancel`, which changes nothing. */
function Ask({ title, text, yes, onYes, onClose }: { title: string; text: string; yes: string; onYes: () => void; onClose: () => void }) {
  return (
    <Modal title={title} compact noClose onClose={onClose}>
      <p>{text}</p>
      <div className="va-actions">
        <button type="button" className="va-button va-main" onClick={() => { onClose(); onYes(); }}>{yes}</button>
        <button type="button" className="va-button" onClick={onClose}>Cancel</button>
      </div>
    </Modal>
  );
}

function SaveForm({ page, layout, draft, onSaved }: { page: Page; layout: Layout; draft: Draft; onSaved: () => void }) {
  const [name, setName] = useState(() => proposedName(draft));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    const reason = !name.trim() ? "A layout needs a name."
      : nameTaken(name, page, layout.own, draft.own)
      ?? (!draft.widgets.length ? "Add a widget first." : draft.widgets.some((w) => !w.title.trim()) ? "Every widget needs a title." : null);
    setError(reason);
    if (reason) return;
    setSaving(true);
    try {
      await layout.save(name);
      onSaved();
    } catch (e) {
      setError(apiMessage(e));
      setSaving(false);
    }
  };
  return (
    <form className="va-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <label className="va-field">Name of the layout
        <input type="text" value={name} maxLength={120} autoFocus onFocus={(e) => e.target.select()} onChange={(e) => { setName(e.target.value); setError(null); }} />
      </label>
      {error && <p className="error-text" role="alert">{error}</p>}
      <button type="submit" className="va-button va-main" disabled={saving} aria-busy={saving}>Save layout</button>
    </form>
  );
}
