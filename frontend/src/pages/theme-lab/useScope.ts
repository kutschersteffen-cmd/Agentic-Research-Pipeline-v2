import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { chooseCompanies, refOf, useCompanyList, useThemeAction, type CompanyScope, type FullScope, type ThemeCompanies, type ThemeState } from "../theme-builder/themeApi";

/** `without_report` comes with the backend of slice 1 of spec theme-lab-three-pages. */
export type ScopeChange = Partial<CompanyScope> & { without_report?: "keep" | "leave_out" };
export type ScopeNow = FullScope & { without_report?: "keep" | "leave_out" };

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
  const choose = useThemeAction(async (patch: ScopeChange) => {
    const next = await chooseCompanies(ref, { ...qc.getQueryData<ThemeCompanies>(key)!.scope, ...patch });
    qc.setQueryData(key, next); // the buttons answer at once, the refetch confirms
    return next;
  }, () => {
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
