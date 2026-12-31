import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { layDots, seeded } from "../src/pages/theme-lab/funnel/layout";
import { FunnelPlayer, type PlayerInput } from "../src/pages/theme-lab/funnel/player";
import type { FunnelNumbers } from "../src/pages/theme-lab/funnel/funnelState";

const numbers = (over: Partial<FunnelNumbers> = {}): FunnelNumbers =>
  ({ universe: 40, companies: 20, withReport: 15, toModel: 10, read: 10, fit: 4, needYou: 2, searching: false, ...over }) as FunnelNumbers;

describe("the dots of a funnel (layout)", () => {
  it("gives the same number for the same key every time", () => {
    expect(seeded(3)).toBe(seeded(3));
    expect(seeded(3)).not.toBe(seeded(4));
  });
  it("lays one dot for each company that comes in, the ones that go on nearest the middle", () => {
    const lay = layDots(30, 10, 200, 120, 60);
    expect(lay.dots).toHaveLength(30);
    expect(lay.dots[0].rank).toBeLessThanOrEqual(lay.dots[29].rank);
    expect(layDots(30, 10, 200, 120, 60)).toEqual(lay);
  });
  it("keeps a stage that does not narrow in a straight order and draws nothing for an empty stage", () => {
    expect(layDots(12, 12, 200, 120, 12).dots).toHaveLength(12);
    expect(layDots(0, 0, 200, 120, 12).dots).toEqual([]);
  });
});

describe("the player of the funnel", () => {
  const draws: number[] = [];
  let canvas: HTMLCanvasElement, parent: HTMLElement, words: HTMLElement[], ctx: Record<string, unknown>;
  const frames: FrameRequestCallback[] = [];
  const player = (still = false) => new FunnelPlayer(canvas, () => words, () => still, onSettled);
  const onSettled = vi.fn();
  const input = (n: FunnelNumbers, running = false): PlayerInput => ({ n, running, fits: new Map(Array.from({ length: n.read }, (_, i) => [`c${i}`, i < n.fit])) });

  beforeEach(() => {
    draws.length = 0; frames.length = 0; onSettled.mockClear();
    ctx = { setTransform: vi.fn(), clearRect: vi.fn(), beginPath: vi.fn(), fill: vi.fn(), arc: vi.fn(() => draws.push(1)), globalAlpha: 1, fillStyle: "" };
    parent = document.createElement("div");
    Object.defineProperty(parent, "clientWidth", { value: 600 });
    Object.defineProperty(parent, "clientHeight", { value: 150 });
    canvas = document.createElement("canvas");
    canvas.getContext = (() => ctx) as unknown as HTMLCanvasElement["getContext"];
    parent.appendChild(canvas);
    words = [0, 1, 2, 3, 4].map(() => document.createElement("li"));
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
  });
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it("draws a finished run at once, every stage with its words, and tells the page when it is settled", () => {
    const p = player();
    p.showFinal(input(numbers()));
    expect(draws.length).toBeGreaterThan(40);
    expect(words.every((w) => w.style.opacity === "1")).toBe(true);
    expect(onSettled).toHaveBeenCalledTimes(1);
  });
  it("draws more dots when the page is drawn again at a new size", () => {
    const p = player();
    p.showFinal(input(numbers()));
    const before = draws.length;
    p.redraw();
    expect(draws.length).toBeGreaterThan(before);
  });
  it("moves a run that is going frame by frame and shows only the stages it has reached", () => {
    const p = player();
    const clock = vi.spyOn(performance, "now").mockReturnValue(0);
    p.set(input(numbers({ searching: true, toModel: 15, read: 0, fit: 0 }), true));
    expect(frames).toHaveLength(1);
    clock.mockReturnValue(1500); // the first stage has come in and the second is on its way
    frames.shift()!(0);
    expect(draws.length).toBeGreaterThan(0);
    expect(frames).toHaveLength(1); // a run that goes keeps asking for the next frame
    expect(words[4].style.opacity).toBe("0");
    expect(onSettled).not.toHaveBeenCalled();
  });
  it("plays a run that has finished from the start when asked to show it again", () => {
    const p = player();
    p.showFinal(input(numbers()));
    p.replay();
    frames.shift()!(0);
    expect(frames).toHaveLength(1);
    p.stop();
    expect(cancelAnimationFrame).toHaveBeenCalled();
  });
  it("draws nothing where the browser cannot draw and shows the words as they are", () => {
    canvas.getContext = (() => null) as unknown as HTMLCanvasElement["getContext"];
    words.forEach((w) => { w.style.opacity = "0"; });
    const p = player();
    p.set(input(numbers()));
    expect(p.canDraw).toBe(false);
    expect(draws).toHaveLength(0);
    expect(words.every((w) => w.style.opacity === "")).toBe(true);
  });
  it("lays a run with no companies in a stage as an empty stage", () => {
    const p = player();
    p.showFinal(input(numbers({ companies: 0, withReport: 0, toModel: 0, read: 0, fit: 0, needYou: 0, universe: 5 })));
    expect(draws.length).toBeGreaterThan(0);
  });
});
