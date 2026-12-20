import "./contextPanel.css";
import { useRef, type KeyboardEvent, type PointerEvent } from "react";
import { PANEL_MAX, PANEL_MIN, PANEL_TAB_LABEL, PANEL_TAB_ORDER, type ContextPanelState } from "../lib/contextPanel";
import type { AskChatState } from "../lib/useAskChat";
import { AskTab } from "./AskTab";

const STEP = 16; // px per arrow key on the grip

/** The context panel on the right of every app page (spec context-panel): a head for the page's selection (or the page title),
 * one tab per thing the selection has, and the Ask tab. With `ask` false (Argus: the panel holds only what belongs to the screen,
 * Steffen 2026-12-15) Ask shows only once asked for (`/`, the palette). `title` is the page's title. */
export function ContextPanel({ panel, chat, title, ask = true }: { panel: ContextPanelState; chat: AskChatState; title: string; ask?: boolean }) {
  const { selection } = panel;
  const fixed = PANEL_TAB_ORDER.filter((t) => selection?.tabs[t] != null);
  const tabs: { id: string; label: string }[] = [
    ...(selection?.panes ?? []).map((p) => ({ id: p.id, label: p.label })),
    ...fixed.map((t) => ({ id: t, label: PANEL_TAB_LABEL[t] })),
    ...(ask || panel.chosen === "ask" ? [{ id: "ask", label: PANEL_TAB_LABEL.ask }] : []),
  ];
  const tab = panel.chosen && tabs.some((t) => t.id === panel.chosen) ? panel.chosen : tabs[0]?.id;
  const pane = selection?.panes?.find((p) => p.id === tab);
  const wide = panel.width >= PANEL_MAX - 24;
  return (
    <aside className="ctx-panel" aria-label="Context">
      <Grip panel={panel} />
      <header className="ctx-head">
        <div>
          <h2>{selection?.title ?? title}</h2>
          {selection?.detail && <p>{selection.detail}</p>}
        </div>
        <button
          type="button"
          className="ctx-close"
          aria-label={wide ? "Compact panel" : "Expand panel"}
          title={wide ? "Compact panel (440 px)" : "Expand panel for tables and briefs (720 px)"}
          aria-pressed={wide}
          onClick={() => panel.setWidth(wide ? 440 : PANEL_MAX)}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {wide ? <path d="M6 4l4 4-4 4M11 4v8" /> : <path d="M10 4L6 8l4 4M5 4v8" />}
          </svg>
        </button>
        <button type="button" className="ctx-close" aria-label="Close panel" onClick={panel.hide}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg>
        </button>
        {selection?.actions && <div className="ctx-actions">{selection.actions}</div>}
        {selection?.chart && <div className="ctx-chart">{selection.chart}</div>}
      </header>
      <div className="ctx-tabs" role="tablist" aria-label="Panel">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" id={`ctx-tab-${t.id}`} aria-controls="ctx-tabpanel" aria-selected={t.id === tab} onClick={() => panel.setTab(t.id)}>{t.label}</button>
        ))}
      </div>
      <div className="ctx-body" role="tabpanel" id="ctx-tabpanel" aria-labelledby={`ctx-tab-${tab}`}>
        {!tab ? <p className="muted ctx-empty">Pick something on the page to see its details here.</p>
          : tab === "ask" ? <>{selection?.ask}<AskTab chat={chat} /></> : pane ? <div className="ctx-pane">{pane.content}</div> : selection?.tabs[tab as "source"]}
      </div>
    </aside>
  );
}

/** The handle on the panel's left edge: drag it, or press ArrowLeft / ArrowRight, to widen / narrow the panel. */
function Grip({ panel }: { panel: ContextPanelState }) {
  // The grip holds the pointer while it is down, so a drag that ends off the window still ends here.
  const start = useRef<{ x: number; width: number } | null>(null);
  const down = (e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    start.current = { x: e.clientX, width: panel.width };
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (start.current) panel.setWidth(start.current.width + start.current.x - e.clientX);
  };
  const key = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    panel.setWidth(panel.width + (e.key === "ArrowLeft" ? STEP : -STEP));
  };
  return (
    <div className="ctx-grip" role="separator" aria-orientation="vertical" aria-label="Resize panel" tabIndex={0}
      aria-valuenow={Math.round(panel.width)} aria-valuemin={PANEL_MIN} aria-valuemax={PANEL_MAX}
      onPointerDown={down} onPointerMove={move} onPointerUp={() => (start.current = null)} onPointerCancel={() => (start.current = null)} onKeyDown={key} />
  );
}
