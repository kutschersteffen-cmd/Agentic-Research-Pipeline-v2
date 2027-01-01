import { useMemo, useRef, useState } from "react";
import type { Arrival, Ask, Part, Place } from "./place";

/** What a window keeps that shows the screens of a schema: `part` is the shown one, `place` goes into `WindowPlace`. */
export function useWindowPlace() {
  const [{ part, arrival }, setShown] = useState<{ part: Part; arrival: Arrival }>({ part: "", arrival: {} });
  const leaving = useRef<Ask | null>(null);
  return useMemo(() => {
    /** Runs `then`, after the question when the shown screen holds input that is not saved. */
    const leave: Ask = (then) => (leaving.current ? leaving.current(then) : then());
    const place: Place = { arrival, leaving, go: (next, handed = {}) => leave(() => setShown({ part: next, arrival: handed })) };
    return { part, place, leave };
  }, [part, arrival]);
}
