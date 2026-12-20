import { useCallback, useRef } from "react";

/** A function with a fixed identity that always calls the latest `fn`. For a callback that a memoised panel selection or an effect
 * holds on to: listing it as a dependency does not re-run them on every render, and it never calls a stale closure. */
export function useStableCallback<A extends unknown[], R>(fn: (...args: A) => R): (...args: A) => R {
  const latest = useRef(fn);
  latest.current = fn;
  return useCallback((...args: A) => latest.current(...args), []);
}
