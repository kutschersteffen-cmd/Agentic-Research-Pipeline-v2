import { useEffect, useRef } from "react";

/** The ref of a tab bar that scrolls sideways where it is wider than the page: the open tab is brought to its middle. `open` names it (add
 * whatever else changes the widths). */
export function useOpenTabInSight<E extends HTMLElement>(...open: unknown[]) {
  const row = useRef<E>(null);
  useEffect(() => {
    const [bar, tab] = [row.current, row.current?.querySelector<HTMLElement>('[aria-current="page"], [aria-selected="true"]')];
    if (bar && tab) bar.scrollLeft = tab.offsetLeft - bar.offsetLeft - (bar.clientWidth - tab.offsetWidth) / 2;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the caller names what moves the tabs
  }, open);
  return row;
}
