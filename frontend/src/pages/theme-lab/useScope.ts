import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { chooseCompanies, refOf, settingsQueue, useCompanyList, useThemeEdit, type CompanyScope, type FullScope, type ThemeCompanies, type ThemeState } from "../theme-builder/themeApi";

export type ScopeChange = Partial<CompanyScope>;
export type ScopeNow = FullScope;

/** One save of settings in the queue: `all` it holds, and what of it `waits` to be sent. More can join until it is `closed`. */
type Edit = { all: ScopeChange; waits: ScopeChange | null; closed?: boolean };

/** The company list of a theme and its settings. A change is saved at once; one made meanwhile joins the save that is under way, or stands behind a profile, a study
 * or a name chosen after that save. `scope` shows all of them, so none is lost. `onSaved` runs when a save has come back. */
export function useScope(theme: ThemeState, onSaved?: () => void) {
  const ref = refOf(theme);
  const qc = useQueryClient();
  const list = useCompanyList(ref);
  const [unsaved, setUnsaved] = useState<ScopeChange | null>(null);
  const key = ["theme-builder", "companies", ref.taxonomyId, ref.version];
  const queue = settingsQueue(ref);
  // The save returns the new list, so it is not asked for again. A setting changes the plan of the next run and the steps of the theme; the coverage
  // only when the index changes. Runs, ratings, studies and profiles stay as they are.
  const choose = useThemeEdit(async (edit: Edit) => {
    let next = qc.getQueryData<ThemeCompanies>(key)!;
    while (edit.waits) {
      const patch = edit.waits;
      edit.waits = null;
      next = await chooseCompanies(ref, { ...next.scope, ...patch });
    }
    edit.closed = true;
    await qc.cancelQueries({ queryKey: key }); // a read that began before the save would put the old settings back
    qc.setQueryData(key, next);
    return next;
  }, (_, edit) => ["state", "run-plan", ...("source_id" in edit.all ? ["coverage"] : [])], onSaved, { ...queue, mutationKey: [...queue.mutationKey, "edit"] });
  const change = (patch: ScopeChange) => {
    setUnsaved((u) => (choose.isPending ? { ...u, ...patch } : patch));
    const last = qc.getMutationCache().findAll({ mutationKey: queue.mutationKey, status: "pending" }).at(-1);
    const edit = last?.options.mutationKey?.at(-1) === "edit" ? (last.state.variables as Edit) : null;
    if (!edit || edit.closed) return choose.mutate({ all: patch, waits: patch });
    edit.all = { ...edit.all, ...patch };
    edit.waits = { ...edit.waits, ...patch };
  };
  const saved = list.data?.scope as ScopeNow | undefined;
  const scope = saved && ({ ...saved, ...(choose.isPending ? unsaved : null) } as ScopeNow);
  return { list, scope, change, choose };
}
