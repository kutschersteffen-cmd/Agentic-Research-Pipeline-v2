import { useCallback, useState } from "react";

/** The width of a workspace's right pane (spec workbench-shell 3.3): 340 px, 280 to 560 px by drag or keyboard, kept per workspace. */
export const PANE_DEFAULT = 340;
export const PANE_MIN = 280;
export const PANE_MAX = 560;

const clamp = (px: number) => Math.min(PANE_MAX, Math.max(PANE_MIN, Math.round(px)));
const keyOf = (workspace: string) => `arp.pane.${workspace}.right`;

function read(workspace: string): number {
  try {
    const n = Number(localStorage.getItem(keyOf(workspace)));
    return Number.isFinite(n) && n > 0 ? clamp(n) : PANE_DEFAULT;
  } catch {
    return PANE_DEFAULT;
  }
}

/** The right pane's width for `workspace` (`argus`, `rdLab`, `transitionIntel`, or `app` for pages of no workspace) and its setters. */
export function usePaneWidth(workspace: string) {
  const [widths, setWidths] = useState<Record<string, number>>({});
  const width = widths[workspace] ?? read(workspace);
  const set = useCallback((px: number) => {
    const next = clamp(px);
    setWidths((w) => ({ ...w, [workspace]: next }));
    try { localStorage.setItem(keyOf(workspace), String(next)); } catch { /* storage blocked: the width lasts until the tab closes */ }
  }, [workspace]);
  const reset = useCallback(() => {
    setWidths((w) => ({ ...w, [workspace]: PANE_DEFAULT }));
    try { localStorage.removeItem(keyOf(workspace)); } catch { /* storage blocked */ }
  }, [workspace]);
  return { width, setWidth: set, reset };
}
