import { createContext, useContext, useEffect } from "react";

/** A Design Studio screen reports its `h1` here, so the browser-tab title and the context panel's head read it (spec design-studio-linear). */
export const ScreenTitleContext = createContext<(title: string | null) => void>(() => undefined);

/** Report `title` while the screen is shown; the report is cleared when the screen goes. */
export function useReportScreenTitle(title: string | null) {
  const report = useContext(ScreenTitleContext);
  useEffect(() => {
    if (title === null) return;
    report(title);
    return () => report(null);
  }, [report, title]);
}
