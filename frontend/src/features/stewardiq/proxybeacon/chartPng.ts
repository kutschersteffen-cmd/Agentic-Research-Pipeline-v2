import { createElement } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { Chart, type ChartType, type Measure } from "./charts";
import type { StatsRow } from "./votingStats";

/** The light values of the tokens the charts read (DESIGN.md, Schneeweiß), so an export looks the same whatever theme the screen has. */
const LIGHT = "--arp-ink:#071426;--arp-ink2:#455B6E;--arp-ink3:#526577;--arp-line:#E6E8EB;--font-mono:ui-monospace,Menlo,Consolas,monospace";
const WIDTH = 760; // the picture is at least this wide; a drawing that needs more (a heat map of 12 years) gets its own width

function chartCss(): string {
  const rules: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      for (const rule of Array.from(sheet.cssRules)) if (rule.cssText.includes(".pb-ch")) rules.push(rule.cssText);
    } catch {
      /* a cross-origin sheet has no readable rules */
    }
  }
  return rules.join("\n");
}

function load(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("The chart could not be drawn as a picture"));
    image.src = src;
  });
}

/** A chart as a base64 PNG on a white ground with the light colours, for the export; null when the browser cannot draw it. */
export async function chartPng(type: ChartType, rows: StatsRow[], measure: Measure): Promise<string | null> {
  const host = document.createElement("div");
  host.style.cssText = `position:fixed;left:-10000px;top:0;width:${WIDTH}px;background:#fff;`;
  document.body.append(host);
  const root = createRoot(host);
  try {
    flushSync(() => root.render(createElement(Chart, { type, rows, measure })));
    const width = Math.max(WIDTH, ...Array.from(host.querySelectorAll("svg"), (s) => Math.ceil(Number(s.getAttribute("viewBox")?.split(" ")[2]) || 0)));
    host.style.width = `${width}px`;
    const height = Math.ceil(host.scrollHeight);
    const body = new XMLSerializer().serializeToString(host.firstElementChild as Element);
    const svg =
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%">` +
      `<div xmlns="http://www.w3.org/1999/xhtml" style="${LIGHT};background:#fff;color:#071426;font-family:Inter,system-ui,sans-serif;width:${width}px">` +
      `<style>${chartCss().replace(/</g, "&lt;")}</style>${body}</div></foreignObject></svg>`;
    const image = await load(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
    const canvas = document.createElement("canvas");
    canvas.width = width * 2;
    canvas.height = height * 2;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png").split(",")[1] ?? null;
  } catch {
    return null;
  } finally {
    root.unmount();
    host.remove();
  }
}
