import { useState } from "react";

/** Holds back rows that arrive while a person reads the list, so that none moves under the finger: `fresh` says how many wait, `show` lets
 * them in. All rows show at first, in another list (`list`), and when none is shown yet. `keep` is a row that must not be held back. */
export function useArrivals<T extends { id: string }>(rows: T[] | undefined, list: string, keep: string | null) {
  const [known, setKnown] = useState<{ list: string; ids: Set<string> } | null>(null);
  if (!rows) return { shown: [] as T[], fresh: 0, show: () => {} };
  const here = known?.list === list ? known : null;
  if (!here || (rows.length > 0 && !rows.some((r) => here.ids.has(r.id)))) {
    if (!here || rows.length > 0) setKnown({ list, ids: new Set(rows.map((r) => r.id)) });
    return { shown: rows, fresh: 0, show: () => {} };
  }
  const shown = rows.filter((r) => here.ids.has(r.id) || r.id === keep);
  return { shown, fresh: rows.length - shown.length, show: () => setKnown({ list, ids: new Set([...here.ids, ...rows.map((r) => r.id)]) }) };
}
