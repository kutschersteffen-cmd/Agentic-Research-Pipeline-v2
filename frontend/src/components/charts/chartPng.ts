import { createElement, type CSSProperties } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { elementPng, lightTokens } from "./elementPng";
import type { Figure, WidgetChartType } from "./widget/figure";
import { Picture } from "./widget/WidgetChart";

const WIDTH = 760;
/** Room on both sides, for labels that are drawn a little wider than they were measured. */
const MARGIN = 24;

/** The chart of a widget with the colours of a palette, as a base64 PNG on white; null when the browser cannot draw it. It is
 * drawn beside the page, so it is there for a widget shown as a table too. */
export async function widgetPng(type: WidgetChartType, figure: Figure, colors: CSSProperties): Promise<string | null> {
  const host = document.createElement("div");
  host.style.cssText = "position:fixed;left:-10000px;top:0";
  document.body.append(host);
  const root = createRoot(host);
  const style = { ...lightTokens(), ...colors, colorScheme: "light", boxSizing: "border-box", width: WIDTH + 2 * MARGIN, padding: `0 ${MARGIN}px`, background: "#fff", color: "var(--arp-ink)", fontFamily: "var(--font-sans)" };
  try {
    flushSync(() => root.render(createElement("div", { style }, createElement("div", { className: "wg-chart" }, createElement(Picture, { type, figure, width: WIDTH, values: true })))));
    return await elementPng(host.firstElementChild as HTMLElement, /\.wg-/);
  } finally {
    root.unmount();
    host.remove();
  }
}
