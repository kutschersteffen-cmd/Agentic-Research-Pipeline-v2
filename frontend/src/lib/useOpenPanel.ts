import { useCallback, useContext, useEffect, useRef } from "react";
import { PanelShowContext, type PanelTab } from "./contextPanel";
import { useNarrow } from "./useNarrow";

/** Below 1600 px the panel starts closed, and a screen whose panel holds what the person came for (a decision box, the Start button) has to open it.
 * The panel is shown once, when `ready` first holds (never on a phone, where it covers the page). The function returned shows it again, for a pick. */
export function useOpenPanel(ready: boolean, tab?: PanelTab): () => void {
  const show = useContext(PanelShowContext);
  const showRef = useRef(show);
  showRef.current = show;
  const phone = useNarrow("(max-width: 759px)");
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || phone || !ready) return;
    opened.current = true;
    showRef.current(tab);
  }, [ready, phone, tab]);
  return useCallback(() => showRef.current(tab), [tab]);
}
