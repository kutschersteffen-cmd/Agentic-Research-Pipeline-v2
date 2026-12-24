// Spec black-hole-orb, slice 2: lib/blackHole.ts against a stand-in WebGL context that records what is sent to it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { createBlackHole } from "../src/lib/blackHole";

type Call = [string, ...unknown[]];

/** A WebGL context that accepts everything and keeps the uniform calls. */
function fakeGl() {
  const calls: Call[] = [];
  const names = new Map<unknown, string>();
  const gl = new Proxy({ VERTEX_SHADER: 1, FRAGMENT_SHADER: 2, COMPILE_STATUS: 3, ARRAY_BUFFER: 4, STATIC_DRAW: 5, FLOAT: 6, TRIANGLES: 7 } as Record<string, unknown>, {
    get(target, key: string) {
      if (key in target) return target[key];
      if (key === "getShaderParameter") return () => true;
      if (key === "getUniformLocation") return (_p: unknown, name: string) => { const loc = { name }; names.set(loc, name); return loc; };
      if (key === "getAttribLocation") return () => 0;
      return (...args: unknown[]) => { calls.push([key, ...args.map((a) => (names.has(a) ? names.get(a) : a))]); return {}; };
    },
  });
  return { gl, calls };
}

function canvasWith(gl: unknown) {
  const canvas = document.createElement("canvas");
  canvas.getContext = (() => gl) as never;
  document.body.append(canvas); // custom properties reach it only inside the document
  return canvas;
}
const uniform = (calls: Call[], fn: string, name: string) => calls.filter((c) => c[0] === fn && c[1] === name).map((c) => c.slice(2));

afterEach(() => {
  document.body.replaceChildren();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.style.removeProperty("--hole-core");
});

describe("createBlackHole", () => {
  it("throws without WebGL, so the component keeps the still drawing", () => {
    const canvas = document.createElement("canvas");
    canvas.getContext = (() => null) as never;
    expect(() => createBlackHole(canvas)).toThrow("WebGL");
  });

  it("draws the full disk at once: size, time, view and one triangle on the first frame", () => {
    const { gl, calls } = fakeGl();
    const hole = createBlackHole(canvasWith(gl));
    hole.frame(0);
    expect(uniform(calls, "uniform1f", "power")[0]).toEqual([1]);
    expect(uniform(calls, "uniform1f", "light")[0]).toEqual([0]);
    expect(uniform(calls, "uniform1f", "tilt")[0]![0]).toBeCloseTo(0.15);
    expect(calls.filter((c) => c[0] === "drawArrays")).toHaveLength(1);
    expect(uniform(calls, "uniform4fv", "clump")[0]![0]).toHaveLength(16);
  });

  it("starts in the light theme's colours, with the core --hole-core, and nothing fades in", () => {
    document.documentElement.dataset.theme = "light";
    document.documentElement.style.setProperty("--hole-core", "#050A12");
    const { gl, calls } = fakeGl();
    const hole = createBlackHole(canvasWith(gl));
    hole.frame(0);
    expect(uniform(calls, "uniform1f", "light")[0]).toEqual([1]);
    expect(uniform(calls, "uniform3fv", "core")[0]![0]).toEqual([5 / 255, 10 / 255, 18 / 255]);
    const first = uniform(calls, "uniform3fv", "stops")[0]![0] as number[];
    expect(first.slice(0, 3)).toEqual([0xa8 / 255, 0x3c / 255, 0x2a / 255]); // #A83C2A, the red end
    expect(first.slice(12, 15)).toEqual([0x24 / 255, 0x58 / 255, 0xc8 / 255]); // #2458C8, the blue end
  });

  it("runs 2.6 times faster at work, stands still while something waits, and blends between", () => {
    const { gl, calls } = fakeGl();
    const hole = createBlackHole(canvasWith(gl));
    const clock = () => (uniform(calls, "uniform1f", "time").at(-1)![0] as number);
    const advance = (seconds: number) => { for (let i = 0; i < seconds * 60; i++) hole.frame(1 / 60); };
    hole.frame(0);
    const t0 = clock();
    advance(3);
    const atRest = clock() - t0;
    hole.set("work");
    advance(5); // the pace blends
    const w0 = clock();
    advance(3);
    const atWork = clock() - w0;
    expect(atWork / atRest).toBeGreaterThan(2.3);
    expect(atWork / atRest).toBeLessThan(2.7);
    hole.set("wait");
    advance(3); // stands still within 3 s
    const s0 = clock();
    advance(2);
    expect(clock() - s0).toBeLessThan(0.05);
    expect((uniform(calls, "uniform4fv", "clump").at(-1)![0] as number[])[14]).toBeGreaterThan(2); // the white spot
    hole.set("rest");
    advance(4);
    const r0 = clock();
    advance(1);
    expect(clock() - r0).toBeGreaterThan(0.8);
  });

  it("turns the view with the pointer up to 0.7 rad sideways, 0.5 down, 0.3 up, and glides back", () => {
    const { gl, calls } = fakeGl();
    const hole = createBlackHole(canvasWith(gl));
    const last = (name: string) => uniform(calls, "uniform1f", name).at(-1)![0] as number;
    hole.aim(5, 5); // clamped to 1
    for (let i = 0; i < 300; i++) hole.frame(1 / 60);
    expect(last("turn")).toBeCloseTo(0.7, 2);
    expect(last("tilt")).toBeCloseTo(0.15 + 0.5, 2);
    hole.aim(-1, -1);
    for (let i = 0; i < 300; i++) hole.frame(1 / 60);
    expect(last("turn")).toBeCloseTo(-0.7, 2);
    expect(last("tilt")).toBeCloseTo(0.15 - 0.3, 2);
    hole.aim(0, 0);
    for (let i = 0; i < 120; i++) hole.frame(1 / 60);
    expect(Math.abs(last("turn"))).toBeLessThan(0.001);
  });

  it("sizes the canvas to the box times the scale, at most at device pixel ratio 2", () => {
    const { gl, calls } = fakeGl();
    const canvas = canvasWith(gl);
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({ width: 520, height: 366 } as DOMRect);
    vi.stubGlobal("devicePixelRatio", 3);
    const hole = createBlackHole(canvas);
    expect([canvas.width, canvas.height]).toEqual([1040, 732]);
    hole.resize(0.5);
    expect([canvas.width, canvas.height]).toEqual([520, 366]);
    expect(calls.filter((c) => c[0] === "viewport").at(-1)).toEqual(["viewport", 0, 0, 520, 366]);
    vi.unstubAllGlobals();
  });

  it("reads the theme again on theme(): the light ground changes the branch of the picture", () => {
    const { gl, calls } = fakeGl();
    const hole = createBlackHole(canvasWith(gl));
    hole.frame(0);
    document.documentElement.dataset.theme = "light";
    hole.theme();
    hole.frame(0);
    expect(uniform(calls, "uniform1f", "light").map((v) => v[0])).toEqual([0, 1]);
  });
});
