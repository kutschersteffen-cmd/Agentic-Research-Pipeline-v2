import type { ThemeRef } from "./address";

const KEY = "arp.themeLab.lastTheme";

/** The left pane keeps the steps of the theme that was open last while a page about all themes is open. */
export function rememberTheme({ taxonomyId, version }: ThemeRef): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ taxonomyId, version }));
  } catch {
    // storage blocked: the pane then shows no theme
  }
}

export function lastTheme(): ThemeRef | null {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "null") as ThemeRef | null;
  } catch {
    return null;
  }
}
