import { createContext, useContext, useMemo, type ReactNode } from "react";

const EditCtx = createContext({ edit: false });
export const useBoard = () => useContext(EditCtx);

/** Whether the metrics below can be edited at all (a ratified version and a viewer cannot). */
export function BoardProvider({ edit, children }: { edit: boolean; children: ReactNode }) {
  const value = useMemo(() => ({ edit }), [edit]);
  return <EditCtx.Provider value={value}>{children}</EditCtx.Provider>;
}
