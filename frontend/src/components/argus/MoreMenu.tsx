import { useRef, useState, type ReactNode } from "react";
import { useAway } from "../../lib/useAway";

/** The links of a page head that are not its next step, behind one button. The menu lies over the page and moves nothing. */
export function MoreMenu({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useAway(open, box, setOpen);
  // A download leaves the menu open, so a failed one can say so in its place.
  return (
    <span className="wb-filter" ref={box}>
      <button type="button" className="secondary" aria-expanded={open} onClick={() => setOpen((v) => !v)}>More</button>
      {open && <span className="wb-filter-menu wb-more" role="group" aria-label="More">{children}</span>}
    </span>
  );
}
