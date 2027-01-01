import { createContext, useCallback, useContext, useId, useMemo, useState, type ReactNode } from "react";
import { PanelHost, PanelPortal } from "../../components/PanelHost";
import { ScreenHead } from "../../components/ScreenHead";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../lib/contextPanel";
import { useMe } from "../../lib/reviewer";
import { useStableCallback } from "../../lib/useStableCallback";
import { errorDetail } from "../../lib/themeLayers";
import type { ThemeState } from "./themeApi";
import { GAP } from "../../lib/gap";

type Tone = "good" | "warn" | "bad" | "run";

export const Pill = ({ tone, children }: { tone?: Tone; children: ReactNode }) => <span className="tb-pill" data-tone={tone}>{children}</span>;

export function StatusPill({ theme }: { theme: ThemeState }) {
  const version = theme.version > 1 || theme.status === "approved" ? `${GAP}v${theme.version}` : "";
  if (theme.status === "approved") return <Pill tone="good">Approved{version}</Pill>;
  if (theme.status === "in_review") return <Pill tone="warn">In review{version}</Pill>;
  if (theme.status === "sent_back") return <Pill tone="warn">Sent back{version}</Pill>;
  return <Pill>Draft{version}</Pill>;
}

/** The tab bar of a page with tabs: the page puts it below the theme and the buttons. */
export const TabBarContext = createContext<ReactNode>(null);

/** A step's page: the bar with the screen's title, below it the theme and the step's buttons, then the question the step answers. */
export function StepPage({ title, name, theme, actions, question, intro, children }: {
  title: string; name?: string; theme?: ThemeState; actions?: ReactNode; question?: string; intro?: ReactNode; children: ReactNode;
}) {
  const tabs = useContext(TabBarContext);
  return (
    <div className="tb-page">
      <ScreenHead title={title} />
      <div className="tb-theme">
        <span className="tb-name">{theme?.name ?? name ?? "New theme"}</span>
        {theme ? <StatusPill theme={theme} /> : <Pill>Draft</Pill>}
        {actions && <div className="tb-actions">{actions}</div>}
      </div>
      {tabs}
      {(question || intro) && <p className="tb-intro">{question && <strong>{question}</strong>} {intro}</p>}
      {children}
    </div>
  );
}

export function Note({ tone, action, children }: { tone?: Tone; action?: ReactNode; children: ReactNode }) {
  return <div className="tb-note" data-tone={tone} role="status"><div>{children}</div>{action}</div>;
}

export const Loading = () => <p className="muted loading" role="status">Loading…</p>;

/** "1 company", "3 companies". */
export const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** What the server refused, in its own words. */
export const Failure = ({ of }: { of: unknown }) => (of ? <p className="tb-failure" role="alert">{errorDetail(of)}</p> : null);

export const Section = ({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) => (
  <section className="tb-section">
    <div className="tb-section-head"><h2>{title}</h2>{actions && <div className="tb-actions">{actions}</div>}</div>
    {children}
  </section>
);

export const Field = ({ label, children }: { label: string; children: ReactNode }) => <label className="tb-field"><span>{label}</span>{children}</label>;

/** From this many rows on, a list gets a search field and scrolls in a window of fixed size. */
export const isLong = (rows: number) => rows > 10;

/** A table over `rows`. A long one can be searched by `name` (unless `search` is false: the page has a search of its own) and keeps its size, whatever the search or a filter (`of`: the rows without it) leaves. */
export function ListWindow<T>({ rows, of = rows.length, name, find, search = true, empty = "Nothing here.", head, children }: {
  rows: T[]; of?: number; name: (row: T) => string; find: string; search?: boolean; empty?: string; head?: ReactNode; children: (shown: T[]) => ReactNode;
}) {
  const [text, setText] = useState("");
  const long = isLong(of);
  const words = search ? text.trim().toLowerCase() : "";
  const shown = long && words ? rows.filter((r) => name(r).toLowerCase().includes(words)) : rows;
  return (
    <>
      {(head || (long && search)) && (
        <div className="tb-list-head">
          {head}
          {long && search && <input type="search" aria-label={find} placeholder={find} value={text} onChange={(e) => setText(e.target.value)} />}
        </div>
      )}
      <div className="tb-table-wrap" data-long={long}>
        {children(shown)}
        {long && shown.length === 0 && <p className="muted">{words ? `Nothing found for “${text.trim()}”.` : empty}</p>}
      </div>
    </>
  );
}

export const Progress = ({ done, of, label }: { done: number; of: number; label: string }) => <progress className="tb-progress" value={done} max={of} aria-label={label} />;

const PANE = "theme-builder";

/** What was picked on a step and is shown in the panel on the right: `pick` opens the panel, `close` closes it. */
export function usePick<T>() {
  const [picked, setPicked] = useState<T | null>(null);
  const show = useShowPanel();
  const hide = useContext(PanelHideContext);
  return {
    picked,
    pick: useCallback((value: T) => { setPicked(value); show(); }, [show]),
    close: useCallback(() => { setPicked(null); hide(); }, [hide]),
  };
}

export function SidePanel({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const clear = useStableCallback(onClose); // a new function on every render would publish the selection on every render
  const selection = useMemo<PanelSelection>(
    () => ({ title, tabs: {}, panes: [{ id: PANE, label: "Details", content: <PanelHost id={PANE} className="tb-pane" /> }], clearOnEscape: clear }),
    [title, clear],
  );
  useContextSelection(selection);
  return <PanelPortal id={PANE}>{children}</PanelPortal>;
}

/** The panel that asks for one sentence: why a box is rejected, or what has to change. */
export function ReasonPanel({ title, label, hint, confirm, busy, error, onConfirm, onClose }: {
  title: string; label: string; hint?: string; confirm: string; busy: boolean; error: unknown; onConfirm: (reason: string) => void; onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <SidePanel title={title} onClose={onClose}>
      <Field label={label}><textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="One sentence" /></Field>
      {hint && <p>{hint}</p>}
      <Failure of={error} />
      <div className="tb-actions">
        <button type="button" disabled={busy || !reason.trim()} aria-busy={busy} onClick={() => onConfirm(reason.trim())}>{confirm}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </SidePanel>
  );
}

/** A button that opens the file dialog; dropping a file on it works too. */
export function FileDrop({ label, busy, onFile }: { label: string; busy: boolean; onFile: (file: File) => void }) {
  const id = useId();
  return (
    <div className="tb-drop" data-box="card" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const file = e.dataTransfer.files[0]; if (file && !busy) onFile(file); }}>
      <label htmlFor={id} className={busy ? "loading" : undefined}>{label}</label>
      <input id={id} type="file" accept="application/pdf,.pdf" disabled={busy} onChange={(e) => { const file = e.target.files?.[0]; if (file) onFile(file); e.target.value = ""; }} />
    </div>
  );
}

/** What the signed-in person may do: analysts work on a theme, an approver who did not submit it approves it; in the dev sign-in one person does both. */
export function useRights() {
  const me = useMe();
  const approvesOwn = me?.approves_own === true;
  return {
    approvesOwn,
    canEdit: me !== null && me.role !== "viewer",
    mayApprove: (submittedBy: string | null | undefined) => me?.role === "approver" && (submittedBy !== me.user_id || approvesOwn),
    submitted: (submittedBy: string | null | undefined) => me !== null && submittedBy === me.user_id,
  };
}
