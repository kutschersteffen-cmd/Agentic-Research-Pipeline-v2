import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { chooseCompanies, refOf, useCompanyList, useThemeEdit, type CompanyScope, type FullScope, type ThemeCompanies, type ThemeState } from "../theme-builder/themeApi";

export type ScopeChange = Partial<CompanyScope>;
export type ScopeNow = FullScope;

/** The company list of a theme and its settings. A change is saved at once; one made while another is saved or the page reads again waits and goes out when that is done,
 * and `scope` shows both, so none is lost. `onSaved` runs when a save has come back. */
export function useScope(theme: ThemeState, onSaved?: () => void) {
  const ref = refOf(theme);
  const qc = useQueryClient();
  const list = useCompanyList(ref);
  const [queued, setQueued] = useState<ScopeChange | null>(null);
  const waiting = useRef<ScopeChange | null>(null);
  const again = useRef<(patch: ScopeChange) => void>(() => undefined);
  const key = ["theme-builder", "companies", ref.taxonomyId, ref.version];
  // The save returns the new list, so it is not asked for again. A setting changes the plan of the next run and the steps of the theme; the coverage
  // only when the index changes. Runs, ratings, studies and profiles stay as they are.
  const choose = useThemeEdit(async (patch: ScopeChange) => {
    const next = await chooseCompanies(ref, { ...qc.getQueryData<ThemeCompanies>(key)!.scope, ...patch });
    await qc.cancelQueries({ queryKey: key }); // a read that began before the save would put the old settings back
    qc.setQueryData(key, next);
    return next;
  }, (_, patch) => ["state", "run-plan", ...("source_id" in patch ? ["coverage"] : [])], () => {
    onSaved?.();
    const later = waiting.current;
    waiting.current = null;
    if (later) again.current(later); else setQueued(null);
  });
  const change = (patch: ScopeChange) => {
    again.current = choose.mutate;
    if (!choose.isPending) { waiting.current = null; setQueued(null); choose.mutate(patch); return; }
    waiting.current = { ...waiting.current, ...patch };
    setQueued((q) => ({ ...q, ...patch }));
  };
  const saved = list.data?.scope as ScopeNow | undefined;
  const scope = saved && ({ ...saved, ...(choose.isPending ? { ...choose.variables, ...queued } : null) } as ScopeNow);
  return { list, scope, change, choose };
}
