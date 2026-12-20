import { useCallback, useContext, useEffect, useRef } from "react";
import { PANEL_DOCKED, PanelShowContext } from "./contextPanel";
import { useNarrow } from "./useNarrow";

/** Below 1101 px the panel starts closed, and a screen whose panel holds what the person came for (a decision box, the Start button) has to open it.
 * The panel is shown once, when `ready` first holds (never on a phone, where it covers the page). `wideOnly`: only from 1101 px, where it pushes the
 * page; below it the screen starts closed until a pick (Steffen 2026-12-20, Review and run results). The function returned shows it again, for a pick. */
export function useOpenPanel(ready: boolean, tab?: string, wideOnly = false): () => void {
  const show = useContext(PanelShowContext);
  const showRef = useRef(show);
  showRef.current = show;
  const phone = useNarrow("(max-width: 759px)");
  const wide = useNarrow(PANEL_DOCKED);
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || phone || !ready || (wideOnly && !wide)) return;
    opened.current = true;
    showRef.current(tab);
  }, [ready, phone, wide, wideOnly, tab]);
  return useCallback(() => showRef.current(tab), [tab]);
}
