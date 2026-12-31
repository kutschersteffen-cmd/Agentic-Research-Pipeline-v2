import { useEffect, useRef, useState } from "react";
import { useInRouterContext, useSearchParams } from "react-router-dom";
import { useDebounced } from "./useDebounced";

/** How long after the last key the typed search is written into the address. */
const ADDRESS_SEARCH_DELAY_MS = 300;

type Address = { asked: string; write: (q: string) => void };
const NO_ADDRESS: Address = { asked: "", write: () => {} };

function useRouted(): Address {
  const [params, setParams] = useSearchParams();
  const write = (q: string) => setParams((p) => {
    const next = new URLSearchParams(p);
    if (q) next.set("q", q); else next.delete("q");
    return next;
  }, { replace: true });
  return { asked: params.get("q") ?? "", write };
}

/** The `q` of the address and the way to change it, beside whatever else the address holds. Outside a router (a list on its own) there is no address:
 * `q` is empty and nothing is written. A component is in a router or not for its whole life, so the order of hooks does not change. */
function useAddress(): Address {
  const routed = useInRouterContext();
  // eslint-disable-next-line react-hooks/rules-of-hooks
  return routed ? useRouted() : NO_ADDRESS;
}

/** The `q` of the address now: where a text that lives in state starts. */
export const useAskedInAddress = (): string => useAddress().asked;

/** Keeps a search text and the address's `q` the same (spec nine-medium-ux-findings, slice 2). 300 ms after the last key the trimmed text is
 * written with replace, so Back leaves the list instead of taking back letters; an empty text removes `q`. An address that changes by itself
 * (a link without `q`, Back, a pasted link) puts its `q` into the field. Where `on` is false the text and the address are left alone.
 * The text must start from the address: use `useSearchInAddress`, or start your state with `useAskedInAddress()`. */
export function useAddressText(text: string, set: (text: string) => void, on = true): void {
  const { asked, write } = useAddress();
  const late = useDebounced(text.trim(), ADDRESS_SEARCH_DELAY_MS);
  const agreed = useRef<string | null>(asked); // what the address and the field last agreed on; our own write is not news
  useEffect(() => {
    if (!on) { agreed.current = null; return; }
    if (asked === agreed.current) return;
    agreed.current = asked;
    if (asked !== text.trim()) set(asked);
  }, [asked, on]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!on || late === asked) return;
    agreed.current = late;
    write(late);
  }, [late]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** `useState("")` for a search field whose text lives in the address too. */
export function useSearchInAddress(): [string, (text: string) => void] {
  const [typed, setTyped] = useState(useAskedInAddress());
  useAddressText(typed, setTyped);
  return [typed, setTyped];
}
