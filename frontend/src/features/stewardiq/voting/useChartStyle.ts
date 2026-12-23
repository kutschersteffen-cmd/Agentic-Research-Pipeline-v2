import { useState } from "react";
import { PALETTES, type PaletteName } from "../../../components/charts/palettes";

/** Palette and values on the charts, kept in this browser. */
export type ChartStyle = { palette: PaletteName; values: boolean };
const KEY = "arp.votingStyle";

function stored(): ChartStyle {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return { palette: saved.palette in PALETTES ? saved.palette : "App", values: saved.values !== false };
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
