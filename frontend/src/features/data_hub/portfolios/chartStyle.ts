import { useState } from "react";
import { PALETTES, type PaletteName } from "../../../components/charts/palettes";

/** How every chart of the Portfolios workspace looks; kept in this browser (spec portfolios-workspace, decision 7). */
export type ChartStyle = { palette: PaletteName; values: boolean };
const KEY = "arp.portfolios.charts";

function stored(): ChartStyle {
  try {
    const { palette, values } = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return { palette: palette in PALETTES ? palette : "App", values: values !== false };
  } catch {
    return { palette: "App", values: true };
  }
}

export function useChartStyle() {
  const [style, setStyle] = useState(stored);
  const change = (next: ChartStyle) => {
    setStyle(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* storage blocked: the choice lasts until the page is left */
    }
  };
  return [style, change] as const;
}
