import "./contextPanel.css";
import { useRef, type KeyboardEvent, type PointerEvent } from "react";
import { PANEL_MAX, PANEL_MIN, PANEL_TAB_LABEL, namedTab, type ContextPanelState, type PanelTab } from "../lib/contextPanel";
import type { AskChatState } from "../lib/useAskChat";
import { AskTab } from "./AskTab";

const STEP = 16; // px per arrow key on the grip

/** The context panel on the right of every app page (spec context-panel): a head for the page's selection (or the page title),
 * one tab per thing the selection has, and always the Ask tab. `title` is the page's title. */
export function ContextPanel({ panel, chat, title }: { panel: ContextPanelState; chat: AskChatState; title: string }) {
  const { selection } = panel;
  const named = Object.keys(selection?.named ?? {});
  const tabs: PanelTab[] = [...named.map(namedTab), ...(["source", "checks", "trace"] as const).filter((t) => selection?.tabs[t] != null), "ask"];
  const labelOf = (t: PanelTab) => (t.startsWith("named:") ? t.slice(6) : PANEL_TAB_LABEL[t as keyof typeof PANEL_TAB_LABEL]);
  const tab = panel.chosen && tabs.includes(panel.chosen) ? panel.chosen : tabs[0];
  return (
    <aside className="ctx-panel" aria-label="Context">
      <Grip panel={panel} />
      <header className="ctx-head">
        <div>
          <h2>{selection?.title ?? title}</h2>
          {selection?.detail && <p>{selection.detail}</p>}
        </div>
        <button type="button" className="ctx-close" aria-label="Close panel" onClick={panel.hide}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg>
        </button>
        {selection?.actions && <div className="ctx-actions">{selection.actions}</div>}
        {selection?.chart && <div className="ctx-chart">{selection.chart}</div>}
      </header>
      <div className="ctx-tabs" role="tablist" aria-label="Panel">
        {tabs.map((t) => (
          <button key={t} type="button" role="tab" id={`ctx-tab-${t.replace(/\W+/g, "-")}`} aria-controls="ctx-tabpanel" aria-selected={t === tab} onClick={() => panel.setTab(t)}>{labelOf(t)}</button>
        ))}
      </div>
      <div className="ctx-body" role="tabpanel" id="ctx-tabpanel" aria-labelledby={`ctx-tab-${tab.replace(/\W+/g, "-")}`}>
        {tab === "ask" ? <>{selection?.ask}<AskTab chat={chat} /></> : tab.startsWith("named:") ? selection?.named?.[tab.slice(6)] : selection?.tabs[tab as "source" | "checks" | "trace"]}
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
