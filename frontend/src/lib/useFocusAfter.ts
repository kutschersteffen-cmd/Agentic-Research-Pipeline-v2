import { useEffect, useRef } from "react";

/** A button that is disabled while its request runs, or gone after it, drops the keyboard focus. Once `busy` ends, the element `id` takes it,
 * unless the person has moved on to another one. */
export function useFocusAfter(busy: boolean, id: string) {
  const was = useRef(busy);
  useEffect(() => {
    if (was.current && !busy && document.activeElement === document.body) document.getElementById(id)?.focus();
    was.current = busy;
  }, [busy, id]);
}
