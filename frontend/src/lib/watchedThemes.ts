import { useCallback, useState } from "react";

// `Watch` on a Theme Radar theme: the server has no such status yet (data gap of spec research-workbench), so the choice is kept in this browser.
const KEY = "arp.watchedThemes";

function read(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** The radar ids being watched, and a toggle for one. */
export function useWatched() {
  const [watched, setWatched] = useState(read);
  const toggle = useCallback((id: string) => {
    setWatched((w) => {
      const next = w.includes(id) ? w.filter((x) => x !== id) : [...w, id];
      try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* storage blocked: the choice lasts while the page is open */ }
      return next;
    });
  }, []);
  return { watched, toggle };
}
