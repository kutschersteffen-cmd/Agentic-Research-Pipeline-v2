import { useCallback, useState } from "react";

// What New theme's Setup tab asks before drafting (spec research-workbench, slice 6). The values have no field on the draft yet (data gap), so
// they are kept in this browser, per draft.

export const SOURCES = ["IEA", "IRENA", "EU Taxonomy", "HS", "Theme catalog", "Filings", "News"] as const;
export const ROLES = ["Core", "Upstream", "Downstream"] as const;

export type SetupValues = { sources: string[]; graph: boolean; roles: string[]; depth: number };
const DEFAULT_SETUP: SetupValues = { sources: ["Theme catalog", "Filings", "News"], graph: true, roles: ["Core", "Upstream", "Downstream"], depth: 2 };

const key = (id: string | null) => `arp.themeSetup.${id ?? "new"}`;

function read(id: string | null): SetupValues {
  try {
    return { ...DEFAULT_SETUP, ...JSON.parse(localStorage.getItem(key(id)) ?? "{}") };
  } catch {
    return DEFAULT_SETUP;
  }
}

/** The Setup values of a draft (`null`: the theme before it is drafted); every change is kept. `keepAs` copies them to the new draft's id. */
export function useThemeSetup(id: string | null) {
  const [values, setValues] = useState(() => read(id));
  const change = useCallback((patch: Partial<SetupValues>) => {
    setValues((v) => {
      const next = { ...v, ...patch };
      try { localStorage.setItem(key(id), JSON.stringify(next)); } catch { /* storage blocked: the choice lasts while the page is open */ }
      return next;
    });
  }, [id]);
  const keepAs = useCallback((newId: string) => {
    try { localStorage.setItem(key(newId), JSON.stringify(values)); } catch { /* as above */ }
  }, [values]);
  return { values, change, keepAs };
}
