import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chartPng } from "../src/features/stewardiq/proxybeacon/voteCharts";

const ROWS = [{ key: "2025", meetings: 1, items: 5, voted: 5, against_management: 2, against_pct: 40 }];

/** jsdom draws nothing: an Image that loads (or fails) on demand and a canvas that records what it was told. */
function stubBrowser({ fails = false, context = true }: { fails?: boolean; context?: boolean } = {}) {
  vi.stubGlobal("Image", class {
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    set src(_: string) { queueMicrotask(() => (fails ? this.onerror?.() : this.onload?.())); }
  });
  const ctx = { fillStyle: "", fillRect: vi.fn(), drawImage: vi.fn() };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue((context ? ctx : null) as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,QUJD");
  return ctx;
}

beforeEach(() => document.head.append(Object.assign(document.createElement("style"), { textContent: ".pb-ch { color: red; } .other { color: blue; }" })));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.head.innerHTML = "";
  document.body.innerHTML = "";
});

describe("chartPng", () => {
  it("draws the chart on a white canvas and returns it as base64 PNG, leaving nothing in the page", async () => {
    const ctx = stubBrowser();
    expect(await chartPng("bar", ROWS, "items")).toBe("QUJD");
    expect(ctx.fillStyle).toBe("#fff");
    expect(ctx.drawImage).toHaveBeenCalledTimes(1);
    expect(document.body.children.length).toBe(0);
  });

  it("makes the picture as wide as a heat map of 12 by 12 groups needs, so no column is cut off", async () => {
    const ctx = stubBrowser();
    const rows = Array.from({ length: 144 }, (_, i) => ({ ...ROWS[0], key: `Company ${Math.floor(i / 12)}`, key2: `Category ${i % 12}` }));
    await chartPng("heatmap", rows, "items");
    const wide = ctx.drawImage.mock.calls[0][3] as number;
    await chartPng("bar", ROWS, "items");
    expect(wide).toBeGreaterThan(760 * 2);
    expect(ctx.drawImage.mock.calls[1][3]).toBe(760 * 2);
  });

  it("gives null when the browser cannot load the picture or has no canvas", async () => {
    stubBrowser({ fails: true });
    expect(await chartPng("bar", ROWS, "items")).toBeNull();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    stubBrowser({ context: false });
    expect(await chartPng("bar", ROWS, "items")).toBeNull();
    expect(document.body.children.length).toBe(0);
  });
});
