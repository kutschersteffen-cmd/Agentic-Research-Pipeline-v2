import "./contextPanel.css";
import { PANEL_DEFAULT, PANEL_MAX, PANEL_MIN, PANEL_TAB_LABEL, PANEL_TAB_ORDER, type ContextPanelState } from "../lib/contextPanel";
import type { AskChatState } from "../lib/useAskChat";
import { AskTab } from "./AskTab";
import { PaneGrip } from "./workbench/PaneGrip";

/** The context panel on the right of every app page (spec context-panel): a head for the page's selection (or the page title),
 * one tab per thing the selection has, and the Ask tab. With `ask` false (Argus: the panel holds only what belongs to the screen,
 * Steffen 2026-12-15) Ask shows only once asked for (`/`, the palette, or the panel opened with its switch). `title` is the page's title. */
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
  const atFoot = !!selection?.actions && !!selection.actionsAtFoot && tab !== "ask";
  const wide = panel.width >= PANEL_MAX - 24;
  return (
    <aside className="ctx-panel" aria-label="Context">
      <PaneGrip label="Resize panel" value={panel.width} min={PANEL_MIN} max={PANEL_MAX} onChange={panel.setWidth} onReset={panel.resetWidth} />
      <header className="ctx-head">
        <h2 title={selection?.title ?? title}>{selection?.title ?? title}</h2>
        {selection?.detail && <p>{selection.detail}</p>}
        <button
          type="button"
          className="ctx-close"
          aria-label={wide ? "Compact panel" : "Expand panel"}
          title={wide ? `Compact panel (${PANEL_DEFAULT} px)` : `Expand panel for tables and briefs (${PANEL_MAX} px)`}
          aria-pressed={wide}
          onClick={() => panel.setWidth(wide ? PANEL_DEFAULT : PANEL_MAX)}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {wide ? <path d="M13 3L9.5 6.5M9.5 3.5v3h3M3 13l3.500-3.500M6.500 12.500v-3h-3" /> : <path d="M9.500 3H13v3.500M13 3L9 7M6.500 13H3V9.500M3 13l4-4" />}
          </svg>
        </button>
        <button type="button" className="ctx-close" aria-label="Close panel" onClick={panel.hide}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg>
        </button>
        {selection?.actions && !atFoot && <div className="ctx-actions">{selection.actions}</div>}
        {selection?.chart && <div className="ctx-chart">{selection.chart}</div>}
      </header>
      <div className={atFoot ? "ctx-unit" : "ctx-plain"}>
        <div className="tabs ctx-tabs" role="tablist" aria-label="Panel">
          {tabs.map((t) => (
            <button key={t.id} type="button" role="tab" id={`ctx-tab-${t.id}`} aria-controls="ctx-tabpanel" aria-selected={t.id === tab} onClick={() => panel.setTab(t.id)}>{t.label}</button>
          ))}
        </div>
        <div className="ctx-body" role="tabpanel" id="ctx-tabpanel" aria-labelledby={`ctx-tab-${tab}`}>
          {!tab ? <p className="muted ctx-empty">Pick something on the page to see its details here.</p>
            : tab === "ask" ? <>{selection?.ask}<AskTab chat={chat} /></> : pane ? <div className="ctx-pane">{pane.content}</div> : selection?.tabs[tab as "source"]}
        </div>
      </div>
      {atFoot && <div className="ctx-foot">{selection.actions}</div>}
    </aside>
  );
}
