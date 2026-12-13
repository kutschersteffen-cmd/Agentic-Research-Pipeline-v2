import { useCallback, useEffect, useState } from "react";

/** Rows drawn above and below the ones in view, so a fast scroll never shows a gap. */
const OVERSCAN = 10;
/** The box height used until the box is measured (and where there is no layout, as in jsdom). */
const FALLBACK_HEIGHT = 540;

type WindowedRows = {
  /** Pass to the scrolling box (a callback ref: the box may mount after the hook does). */
  boxRef: (el: HTMLElement | null) => void;
  /** Draw rows `start` up to (not including) `end`. */
  start: number;
  end: number;
  /** Heights of the two spacer rows that keep the scrollbar true to all `count` rows. */
  before: number;
  after: number;
  scrollToTop: () => void;
};

/**
 * Which rows of a fixed-row-height table to draw, for a box that scrolls (`overflow: auto`) and whose table
 * starts with a sticky header row exactly one row tall. Draws the rows that intersect the box plus 10 each
 * side. Another table can use it with its own `count` and `rowHeight`.
 */
export function useWindowedRows(count: number, rowHeight: number): WindowedRows {
  const [box, boxRef] = useState<HTMLElement | null>(null);
  // The first row in view, not the pixel offset: a scroll within one row changes nothing drawn.
  const [view, setView] = useState({ row: 0, height: FALLBACK_HEIGHT });

  useEffect(() => {
    if (!box) return;
    const read = () => {
      const row = Math.floor(box.scrollTop / rowHeight);
      const height = box.clientHeight || FALLBACK_HEIGHT;
      setView((v) => (v.row === row && v.height === height ? v : { row, height }));
    };
    read();
    box.addEventListener("scroll", read, { passive: true });
    const resize = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    resize?.observe(box);
    return () => {
      box.removeEventListener("scroll", read);
      resize?.disconnect();
    };
  }, [box, rowHeight]);

  const scrollToTop = useCallback(() => {
    if (box) box.scrollTop = 0;
    setView((v) => (v.row === 0 ? v : { ...v, row: 0 }));
  }, [box]);

  // Data row i sits below the header, so it spans (i + 1) to (i + 2) rows from the top of the content.
  const start = Math.min(Math.max(0, view.row - 1 - OVERSCAN), count);
  const end = Math.max(start, Math.min(count, view.row + Math.ceil(view.height / rowHeight) + OVERSCAN));
  return { boxRef, start, end, before: start * rowHeight, after: (count - end) * rowHeight, scrollToTop };
}
