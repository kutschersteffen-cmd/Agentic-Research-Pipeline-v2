// Spec black-hole-orb, slice 2: the landing picture's component with a stand-in for the drawing (AC-26a to AC-27b).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render } from "@testing-library/react";

const hole = vi.hoisted(() => ({ frames: 0, sizes: [] as number[], states: [] as string[], aims: [] as number[][], fail: false }));
vi.mock("../src/lib/blackHole", () => ({
  createBlackHole: () => {
    if (hole.fail) throw new Error("WebGL is not available");
    return {
      set: (s: string) => hole.states.push(s),
      aim: (x: number, y: number) => hole.aims.push([x, y]),
      theme: () => {},
      resize: (k: number) => hole.sizes.push(k),
      frame: () => { hole.frames += 1; },
    };
  },
}));

let queue: FrameRequestCallback[] = [];
let visibility: DocumentVisibilityState = "visible";
const observers: { fire: (inView: boolean) => void }[] = [];

beforeEach(() => {
  vi.resetModules(); // the component remembers a machine too slow for it until the page is loaded again
  hole.frames = 0;
  hole.sizes = [];
  hole.states = [];
  hole.aims = [];
  hole.fail = false;
  queue = [];
  visibility = "visible";
  observers.length = 0;
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => queue.push(cb));
  vi.stubGlobal("cancelAnimationFrame", (id: number) => { queue[id - 1] = () => {}; });
  vi.stubGlobal("IntersectionObserver", class {
    cb: IntersectionObserverCallback;
    constructor(cb: IntersectionObserverCallback) {
      this.cb = cb;
      observers.push({ fire: (inView) => this.cb([{ isIntersecting: inView } as IntersectionObserverEntry], this as unknown as IntersectionObserver) });
    }
    observe() {}
    disconnect() {}
  });
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function mount(state: "rest" | "work" | "wait" = "rest") {
  const { BlackHole } = await import("../src/components/BlackHole");
  const view = render(<BlackHole state={state} />);
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); // the module loads
  return view;
}
let clock = 0;
/** Runs `n` frames, `ms` apart. */
function run(n: number, ms: number) {
  for (let i = 0; i < n; i++) {
    const cb = queue.shift();
    if (!cb) return;
    clock += ms;
    act(() => cb(clock));
  }
}

describe("BlackHole", () => {
  it("starts as the still drawing, then shows a canvas and hides the svg once the first frame is drawn (AC-26a)", async () => {
    const { BlackHole } = await import("../src/components/BlackHole");
    const first = render(<BlackHole state="rest" />);
    expect(first.container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("still"); // before the module has loaded
    expect(first.container.querySelector("canvas")).toBeNull();
    cleanup();
    const view = await mount();
    const box = view.container.querySelector(".black-hole")!;
    expect(box.getAttribute("data-draw")).toBe("live");
    expect(box.querySelectorAll("canvas")).toHaveLength(1);
    expect(box.querySelector("svg")!.style.visibility).toBe("hidden");
    run(200, 16);
    expect(box.getAttribute("data-draw")).toBe("live");
    expect(box.querySelectorAll("canvas")).toHaveLength(1);
    expect(hole.frames).toBeGreaterThan(150);
  });

  it("passes the state on, also when it changes", async () => {
    const view = await mount("work");
    expect(hole.states).toEqual(["work"]);
    const { BlackHole } = await import("../src/components/BlackHole");
    view.rerender(<BlackHole state="wait" />);
    expect(hole.states).toEqual(["work", "wait"]);
  });

  it("lowers the resolution on a slow machine and gives the picture up for good at the floor (AC-26b)", async () => {
    const { container } = await mount();
    const box = container.querySelector(".black-hole")!;
    const seen: string[] = [box.getAttribute("data-draw")!];
    for (let i = 0; i < 200; i++) {
      run(1, 60);
      const now = box.getAttribute("data-draw")!;
      if (now !== seen[seen.length - 1]) seen.push(now);
    }
    expect(seen).toEqual(["live", "still"]);
    expect(box.querySelector("canvas")).toBeNull();
    expect(Math.min(...hole.sizes)).toBe(0.5);
    expect(hole.sizes.every((k) => k >= 0.5 && k < 1)).toBe(true);
  });

  it("does not lower the resolution for single slow frames on a smooth machine", async () => {
    const { container } = await mount();
    for (let i = 0; i < 20; i++) { run(30, 16); run(1, 100); }
    expect(hole.sizes).toEqual([]);
    expect(container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("live");
  });

  it("gives the picture up after three counted frames over 200 ms, without stepping down first", async () => {
    const { container } = await mount();
    const box = container.querySelector(".black-hole")!;
    run(1, 16); // the first frame does not count
    run(2, 500);
    expect(box.getAttribute("data-draw")).toBe("live");
    run(1, 500);
    expect(box.getAttribute("data-draw")).toBe("still");
    expect(box.querySelector("canvas")).toBeNull();
    expect(hole.sizes).toEqual([]);
  });

  it("keeps the picture when one or two slow frames come between smooth ones", async () => {
    const { container } = await mount();
    for (let i = 0; i < 20; i++) { run(5, 16); run(2, 500); }
    run(5, 16);
    expect(container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("live");
  });

  it("keeps a machine at 40 ms per frame live, at half resolution (never gives up below a mean of 50 ms)", async () => {
    const { container } = await mount();
    run(200, 40);
    expect(container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("live");
    expect(Math.min(...hole.sizes)).toBe(0.5);
  });

  it("turns the view with the pointer and back when it leaves (AC-25)", async () => {
    const { container } = await mount();
    const box = container.querySelector(".black-hole")!;
    vi.spyOn(box, "getBoundingClientRect").mockReturnValue({ left: 100, top: 50, width: 200, height: 100 } as DOMRect);
    const at = (type: string, clientX: number, clientY: number, pointerType = "mouse") => {
      const e = new Event(type, { bubbles: true }) as Event & { clientX: number; clientY: number; pointerType: string };
      Object.assign(e, { clientX, clientY, pointerType });
      act(() => { box.dispatchEvent(e); });
    };
    at("pointermove", 300, 100);
    at("pointermove", 100, 50);
    at("pointerleave", 0, 0);
    expect(hole.aims).toEqual([[1, 0], [-1, -1], [0, 0]]);
    vi.useFakeTimers();
    at("pointerup", 200, 100, "touch");
    vi.advanceTimersByTime(900);
    vi.useRealTimers();
    expect(hole.aims.at(-1)).toEqual([0, 0]);
    expect(hole.aims).toHaveLength(4);
  });

  it("draws again right after a resize, since setting the canvas size clears it", async () => {
    let resized: () => void = () => {};
    vi.stubGlobal("ResizeObserver", class {
      constructor(cb: () => void) { resized = cb; }
      observe() {}
      disconnect() {}
    });
    await mount();
    const frames = hole.frames;
    const sizes = hole.sizes.length;
    act(() => resized());
    expect(hole.sizes.length).toBe(sizes + 1);
    expect(hole.frames).toBe(frames + 1);
  });

  it("falls back to the drawing when the context is lost (AC-26c)", async () => {
    const { container } = await mount();
    const canvas = container.querySelector("canvas")!;
    act(() => { canvas.dispatchEvent(new Event("webglcontextlost", { cancelable: true })); });
    const box = container.querySelector(".black-hole")!;
    expect(box.getAttribute("data-draw")).toBe("still");
    expect(box.querySelector("canvas")).toBeNull();
  });

  it("stays a drawing when the drawing module fails, e.g. without WebGL", async () => {
    hole.fail = true;
    const { container } = await mount();
    const box = container.querySelector(".black-hole")!;
    expect(box.getAttribute("data-draw")).toBe("still");
    expect(box.querySelector("canvas")).toBeNull();
    expect(queue).toHaveLength(0);
  });

  it("stays a drawing under reduced motion and asks for no frame", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce"), addEventListener() {}, removeEventListener() {} }));
    const { container } = await mount();
    expect(container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("still");
    expect(queue).toHaveLength(0);
    expect(hole.frames).toBe(0);
  });

  it("gives the canvas up when reduced motion is turned on while the page is open", async () => {
    let change: () => void = () => {};
    const query = { matches: false, addEventListener: (_: string, f: () => void) => { change = f; }, removeEventListener() {} };
    vi.stubGlobal("matchMedia", () => query);
    const { container } = await mount();
    const box = container.querySelector(".black-hole")!;
    expect(box.getAttribute("data-draw")).toBe("live");
    query.matches = true;
    act(() => change());
    expect(box.getAttribute("data-draw")).toBe("still");
    expect(box.querySelector("canvas")).toBeNull();
  });

  it("draws nothing while the tab is hidden and goes on afterwards (AC-27a)", async () => {
    const { container } = await mount();
    run(5, 16);
    visibility = "hidden";
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    run(5, 16); // the pending callbacks fire but draw nothing
    const before = hole.frames;
    run(600, 16);
    expect(hole.frames).toBe(before);
    visibility = "visible";
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    run(20, 16);
    expect(hole.frames).toBeGreaterThan(before);
    expect(container.querySelector(".black-hole")!.getAttribute("data-draw")).toBe("live");
  });

  it("draws nothing while the picture is out of sight (AC-27b)", async () => {
    await mount();
    run(5, 16);
    act(() => observers[0].fire(false));
    run(5, 16);
    const before = hole.frames;
    run(60, 16);
    expect(hole.frames).toBe(before);
    act(() => observers[0].fire(true));
    run(10, 16);
    expect(hole.frames).toBeGreaterThan(before);
  });
});

describe("the drawing code stays out of the first script (AC-23b)", () => {
  it("is the only source with a fragment shader and is only ever loaded by a dynamic import", async () => {
    const { readdirSync, readFileSync, statSync } = await import("node:fs");
    const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => (statSync(`${dir}/${f}`).isDirectory() ? files(`${dir}/${f}`) : [`${dir}/${f}`]));
    const src = files("src").filter((f) => /\.(ts|tsx)$/.test(f));
    expect(src.filter((f) => readFileSync(f, "utf8").includes("gl_FragColor"))).toEqual(["src/lib/blackHole.ts"]);
    const imports = src.filter((f) => /from "(\.\.?\/)+(lib\/)?blackHole"/.test(readFileSync(f, "utf8")));
    for (const f of imports) expect(readFileSync(f, "utf8")).not.toMatch(/^import (?!type)[^\n]*from "(\.\.?\/)+(lib\/)?blackHole"/m);
  });
});
