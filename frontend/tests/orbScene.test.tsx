// The drawn Orb's scene without a GPU (docs/superpowers/specs/2026-12-12-orb-drawn.md, Slice 1): the renderer, the composer
// and the passes are stand-ins; everything else is real three.js, so the choreography and the final pass's colours are exercised.
import { describe, expect, it, vi } from "vitest";

const composer = vi.hoisted(() => ({ added: [] as unknown[], renders: 0, disposed: false }));
vi.mock("three", async (orig) => ({
  ...(await orig<typeof import("three")>()),
  WebGLRenderer: class {
    extensions = { has: () => false };
    setClearColor() {}
    setPixelRatio() {}
    setSize() {}
    dispose() {}
    forceContextLoss() {}
  },
}));
vi.mock("three/examples/jsm/postprocessing/EffectComposer.js", () => ({
  EffectComposer: class {
    addPass(p: unknown) { composer.added.push(p); }
    setPixelRatio() {}
    setSize() {}
    render() { composer.renders++; }
    dispose() { composer.disposed = true; }
  },
}));
vi.mock("three/examples/jsm/postprocessing/RenderPass.js", () => ({ RenderPass: class {} }));
vi.mock("three/examples/jsm/postprocessing/ShaderPass.js", () => ({
  ShaderPass: class {
    uniforms: Record<string, { value: unknown }>;
    constructor(shader: { uniforms: Record<string, { value: unknown }> }) { this.uniforms = shader.uniforms; }
    dispose() {}
  },
}));
import { createOrbScene } from "../src/orb/orbScene";

const look = { ground: [0.1, 0.2, 0.3], ink: [0.4, 0.5, 0.6], hot: [0.7, 0.8, 0.9] } as const;
const ctx2d = new Proxy({}, { get: () => () => ({ addColorStop() {} }) });
HTMLCanvasElement.prototype.getContext = (() => ctx2d) as unknown as typeof HTMLCanvasElement.prototype.getContext;

const make = (quality: "high" | "medium" | "low" = "high") =>
  createOrbScene(document.createElement("canvas"), {} as WebGL2RenderingContext, { quality, intro: true, look });
type Pass = { uniforms: { uBg: { value: { toArray(): number[] } }; uInk: { value: { toArray(): number[] } }; uInkH: { value: { toArray(): number[] } } } };
const finalPass = () => composer.added[composer.added.length - 1] as Pass;

describe("createOrbScene", () => {
  it("starts with the look it is given and changes it with setLook", () => {
    const scene = make();
    const pass = finalPass();
    expect([pass.uniforms.uBg.value.toArray(), pass.uniforms.uInk.value.toArray(), pass.uniforms.uInkH.value.toArray()]).toEqual([[...look.ground], [...look.ink], [...look.hot]]);
    scene.setLook({ ground: [1, 1, 1], ink: [0, 0, 0], hot: [0.5, 0.5, 0.5] });
    expect([pass.uniforms.uBg.value.toArray(), pass.uniforms.uInk.value.toArray(), pass.uniforms.uInkH.value.toArray()]).toEqual([[1, 1, 1], [0, 0, 0], [0.5, 0.5, 0.5]]);
    scene.dispose();
  });

  it("draws a frame through the composer in every phase, at every quality, and survives a transformation", () => {
    composer.renders = 0;
    for (const quality of ["high", "medium", "low"] as const) {
      const scene = make(quality);
      scene.resize(600, 2);
      scene.pointer(300, 300, true);
      for (const phase of ["assembling", "locked", "idle"] as const) scene.frame(0.1, phase, false);
      scene.transform();
      for (let i = 0; i < 40; i++) scene.frame(0.1, "folding", true);
      scene.commit();
      scene.setQuality("low", 1);
      scene.frame(0.1, "speaking", true);
      scene.pointer(null, null, false);
      scene.dispose();
    }
    expect(composer.renders).toBe(3 * (3 + 40 + 1));
    expect(composer.disposed).toBe(true);
  });
});
