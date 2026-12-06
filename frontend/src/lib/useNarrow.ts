import { useSyncExternalStore } from "react";

const NARROW = "(max-width: 760px)";

/** True on a phone-width screen, where the trace is a list instead of columns. */
export function useNarrow(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia(NARROW);
      query.addEventListener("change", notify);
      return () => query.removeEventListener("change", notify);
    },
    () => window.matchMedia(NARROW).matches,
  );
}
