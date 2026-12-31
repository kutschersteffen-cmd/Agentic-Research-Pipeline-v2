// A screen holding unsaved work registers a check here; the app asks it
// before navigating to another screen. One screen at a time can hold one.
let guard: { check: () => boolean; query: boolean } | null = null;

/** `query`: the screen also asks when only the query of its address changes (a form that the new query would reset). */
export function setLeaveGuard(check: (() => boolean) | null, options?: { query?: boolean }) {
  guard = check && { check, query: !!options?.query };
}

/** True when nothing would be lost, or the person agreed to lose it. `queryOnly`: only the query of the address changes. */
export function canLeave(queryOnly = false) {
  return !guard || (queryOnly && !guard.query) || guard.check();
}
