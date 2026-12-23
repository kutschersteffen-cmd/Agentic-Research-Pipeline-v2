import { afterEach, describe, expect, it, vi } from "vitest";
import { widgetPng } from "../src/components/charts/chartPng";
import type { Figure } from "../src/components/charts/widget/figure";

const FIGURE: Figure = { title: "Votes by year", rows: [{ key: "2025", label: "2025", values: [40] }], series: [{ name: "Votes", color: 0 }], format: String };
const draw = () => widgetPng("ranking", FIGURE, {});

/** jsdom draws nothing: an Image that loads (or fails) on demand and a canvas that records what it was told. */
function stubBrowser({ fails = false, context = true }: { fails?: boolean; context?: boolean } = {}) {
  vi.stubGlobal("Image", class {
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    set src(_: string) { queueMicrotask(() => (fails ? this.onerror?.() : this.onload?.())); }
  });
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(808);
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(200);
  const ctx = { fillStyle: "", fillRect: vi.fn(), drawImage: vi.fn() };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue((context ? ctx : null) as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,QUJD");
  return ctx;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("widgetPng", () => {
  it("draws the chart on a white canvas and returns it as base64 PNG, leaving nothing in the page", async () => {
    const ctx = stubBrowser();
    expect(await draw()).toBe("QUJD");
    expect(ctx.fillStyle).toBe("#fff");
    expect(ctx.drawImage).toHaveBeenCalledTimes(1);
    expect(document.body.children.length).toBe(0);
  });

  it("gives null when the browser cannot load the picture or has no canvas", async () => {
    stubBrowser({ fails: true });
    expect(await draw()).toBeNull();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    stubBrowser({ context: false });
    expect(await draw()).toBeNull();
    expect(document.body.children.length).toBe(0);
  });
});
