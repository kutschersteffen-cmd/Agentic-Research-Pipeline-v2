import { useState } from "react";
import { useSearchParams } from "react-router-dom";

/** The search part of the address, with a change visible in the same render. The router applies a change as a transition, so a tick box
 * bound to the address alone would stay as it was for a moment after the click. */
export function useAddress(): [URLSearchParams, (change: (now: URLSearchParams) => URLSearchParams, options?: { replace?: boolean }) => void] {
  const [params, setParams] = useSearchParams();
  const [ahead, setAhead] = useState<{ from: string; to: URLSearchParams } | null>(null);
  const from = params.toString();
  const waiting = ahead?.from === from;
  if (ahead && !waiting) setAhead(null); // the router has caught up
  const shown = waiting ? ahead.to : params;
  return [shown, (change, options) => {
    const to = change(shown);
    setAhead({ from, to });
    setParams(to, options);
  }];
}
