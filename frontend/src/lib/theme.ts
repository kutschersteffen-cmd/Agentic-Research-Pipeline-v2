import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";

/** Keep in step with public/theme-init.js, which sets data-theme on <html> before first paint. */
const KEY = "arp.theme";

function currentTheme(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

/** The theme and a switch. The choice lives in `data-theme` on <html> (the CSS reads it) and in localStorage. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add("theme-switching"); // no colour fades at its own pace: the whole page changes at once
    root.dataset.theme = theme;
    void root.offsetWidth;
    const timer = setTimeout(() => root.classList.remove("theme-switching"), 40);
    return () => clearTimeout(timer);
  }, [theme]);
  const toggle = useCallback(() => {
    const next: Theme = theme === "light" ? "dark" : "light";
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* storage blocked: the choice lasts until the tab closes */
    }
    setTheme(next);
  }, [theme]);
  return [theme, toggle];
}
