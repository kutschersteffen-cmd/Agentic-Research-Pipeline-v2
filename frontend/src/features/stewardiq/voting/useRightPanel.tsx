import { useCallback, useContext, useMemo, useState } from "react";
import { PanelHost } from "../../../components/PanelHost";
import { PanelHideContext, useContextSelection, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import type { Line } from "./api";
import type { Company } from "./company";
import type { Filters } from "./filters";
import type { Page, Widget } from "./layouts";
import { headingOf, type Detail } from "./openDetails";

export const PANEL = "voting-analytics";
/** What the right panel shows. `of`: the page or company the details were opened on; `votesOf`: the company whose other votes stand beside
 * them. `titled`: the title of a new widget still follows its settings until the person writes one. */
type Panel = { kind: "filters" } | { kind: "widget"; id: string; adding: boolean; titled: boolean } | { kind: "details"; of: string; votesOf: { filters: Filters } | null; detail: Detail };

/** The right panel of a page: its filters, the settings of a widget, or the details of a vote, a meeting or a reason. */
export function useRightPanel(page: Page, company: Company | null | undefined, widgets: Widget[] | undefined) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const showPanel = useShowPanel();
  const hidePanel = useContext(PanelHideContext);
  const open = (next: Panel) => { setPanel(next); showPanel(); };
  const close = useCallback(() => { setPanel(null); hidePanel(); }, [hidePanel]);

  const edited = panel?.kind === "widget" ? widgets?.find((w) => w.id === panel.id) : undefined;
  const here = company?.key ?? page; // details belong to what was on the page when they were opened
  const detail = panel?.kind === "details" && panel.of === here ? panel.detail : null;
  const heading = panel?.kind === "filters" ? "Filters" : detail ? headingOf(detail) : edited ? (panel?.kind === "widget" && panel.adding ? "Add widget" : "Edit widget") : null;
  useContextSelection(useMemo<PanelSelection | null>(() => heading === null ? null : {
    title: heading, tabs: {}, panes: [{ id: PANEL, label: heading === "Filters" ? "Filters" : detail ? "Details" : "Widget", content: <PanelHost id={PANEL} /> }], clearOnEscape: close,
  }, [heading, detail, close]));

  const openDetail = useCallback((next: Detail) => {
    const companyOf = (line: Line) => ({ filters: { company: [line.isin ?? line.company], source: [line.source] } });
    setPanel((before) => ({
      kind: "details", of: here, detail: next,
      votesOf: company ?? (next.kind === "vote" ? companyOf(next.line) : before?.kind === "details" ? before.votesOf : null),
    }));
    showPanel();
  }, [here, company, showPanel]);

  return { panel, setPanel, open, close, edited, detail, votesOf: panel?.kind === "details" ? panel.votesOf : null, openDetail };
}
