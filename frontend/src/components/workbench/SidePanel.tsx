import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { PANEL_DOCKED, PanelShowContext, PanelShownContext, useContextSelection, type PanelSelection } from "../../lib/contextPanel";
import { useNarrow } from "../../lib/useNarrow";

/** Shows its children in the app's right panel for as long as it is rendered. The children stay part of the page: they read its
 * state like everything else on it. `onClose` runs when the person closes the panel. */
export function SidePanel({ title, tab, onClose, besideOnly = false, children }: {
  title: string;
  /** The name of the panel's first tab. */
  tab: string;
  onClose: () => void;
  /** Opens by itself only as a column beside the page, never over it: for what stands there without being asked for. */
  besideOnly?: boolean;
  children: ReactNode;
}) {
  const [place, setPlace] = useState<HTMLElement | null>(null);
  const show = useContext(PanelShowContext);
  const shown = useContext(PanelShownContext);
  const opens = useNarrow(PANEL_DOCKED) || !besideOnly;
  const latest = useRef({ show, onClose });
  latest.current = { show, onClose };

  const selection = useMemo<PanelSelection>(() => ({
    title,
    tabs: {},
    panes: [{ id: "page", label: tab, content: <div ref={setPlace} /> }],
    clearOnEscape: () => latest.current.onClose(),
  }), [title, tab]);
  useContextSelection(selection);

  useLayoutEffect(() => { if (opens) latest.current.show(); }, [opens]);
  const wasShown = useRef(false);
  useEffect(() => {
    if (wasShown.current && !shown) latest.current.onClose();
    wasShown.current = shown;
  }, [shown]);

  return place && createPortal(children, place);
}
