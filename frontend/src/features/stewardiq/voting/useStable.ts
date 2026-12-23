import { useCallback, useEffect, useRef } from "react";

/** A callback that stays the same between renders and always runs the newest version, so passing it down redraws nothing. */
export function useStable<A extends unknown[]>(callback: (...args: A) => void): (...args: A) => void {
  const newest = useRef(callback);
  useEffect(() => { newest.current = callback; });
  return useCallback((...args: A) => newest.current(...args), []);
}
