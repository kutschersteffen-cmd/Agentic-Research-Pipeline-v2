import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useContextSelection, useShowSource, type PanelSelection } from "../lib/contextPanel";
import { SourcePanel, type ActiveSource } from "./SourcePanel";

/** The open source of a list page: `open` shows a document in the context panel's `Source` tab, `close` removes the tab
 * (so does `Escape`). Nothing open: the panel has `Ask` only. */
export function useSourcePanel() {
  const [source, setSource] = useState<ActiveSource | null>(null);
  const close = useCallback(() => setSource(null), []);
  const showSource = useShowSource();
  const open = useCallback((s: ActiveSource) => { setSource(s); showSource(); }, [showSource]);
  const selection = useMemo<PanelSelection | null>(
    () => source && { title: source.title, clearOnEscape: close, tabs: { source: <SourcePanel inPanel source={source} onClose={close} /> } },
    [source, close],
  );
  useContextSelection(selection);
  return { source, open, close };
}

/**
 * A list with its source document beside it, for the Argus results page (the Data Library and the theme matches show
 * theirs in the context panel: `useSourcePanel`). The document opens on the right and Esc closes it; `showEmpty` keeps a
 * hint panel in place while nothing is open.
 */
export function SourceSplit({ source, onClose, showEmpty = false, className, children }: { source: ActiveSource | null; onClose: () => void; showEmpty?: boolean; className?: string; children: ReactNode }) {
  useEffect(() => {
    if (!source) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target as HTMLElement | null)?.closest?.("input, textarea, select, dialog, [role='dialog']")) return;
      onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [source, onClose]);
  return (
    <div className={`split-review${className ? ` ${className}` : ""}`}>
      <div className="split-review-main">{children}</div>
      {(source || showEmpty) && <SourcePanel source={source} onClose={onClose} />}
    </div>
  );
}
