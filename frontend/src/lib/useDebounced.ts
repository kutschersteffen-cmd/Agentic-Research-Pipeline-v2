import { useEffect, useState } from "react";

/** `value` once it has not changed for `ms`: what a person types is searched when they pause. */
export function useDebounced<T>(value: T, ms: number): T {
  const [late, setLate] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setLate(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return late;
}
