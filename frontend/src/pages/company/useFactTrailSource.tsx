import { useCallback, useMemo, useRef } from "react";
import { useContextSelection, useShowSource, type PanelSelection } from "../../lib/contextPanel";
import type { FactCitation, FactTrail } from "../../types";
import { FactTrailPanel } from "./FactTrailPanel";
import { shownFieldId } from "./companyQuery";

/** Shows the open fact's trail in the context panel's `Source` tab: the panel head names the field (`period_end · basis`
 * under it), `Escape` and `Close source` call `onClose`. `selected` is the open fact's id, null when none is open.
 * Returns the function the page calls when it opens a trail, so a closed panel opens again. */
export function useFactTrailSource(selected: number | null, trail: FactTrail | null, error: string, onClose: () => void, onOpenCitation: (c: FactCitation) => void) {
  const latest = useRef({ onClose, onOpenCitation }); // the page's handlers are new on every render: the published selection must not be
  latest.current = { onClose, onOpenCitation };
  const close = useCallback(() => latest.current.onClose(), []);
  const open = useCallback((c: FactCitation) => latest.current.onOpenCitation(c), []);
  const selection = useMemo<PanelSelection | null>(() => selected == null ? null : {
    title: trail ? shownFieldId(trail.field_id) : "Fact trail",
    detail: [trail?.period_end, trail?.basis].filter(Boolean).join(" · ") || undefined,
    clearOnEscape: close,
    tabs: { source: <FactTrailPanel trail={trail} error={error} onClose={close} onOpenCitation={open} /> },
  }, [selected, trail, error, close, open]);
  useContextSelection(selection);
  return useShowSource();
}
