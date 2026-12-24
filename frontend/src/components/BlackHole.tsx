import { useEffect, useRef, useState } from "react";
import type { HoleDrawing, HoleState } from "../lib/blackHole";
import { MarkDrawing } from "./OrbMark";

const SLOW_MS = 26; // a smoothed frame time above this lowers the resolution
const FLOOR = 0.5; // the lowest resolution, as a share of the device's
const FLOOR_MEAN_MS = 50; // a mean above this at the lowest resolution: a machine without a graphics card
const SETTLE = 8; // frames to look at before the resolution changes again
const SPIKE_MS = 40; // one frame counts at most this much, so a single hitch (a busy page, a tab switch) does not lower the resolution
const WEIGHT = 0.05; // of each frame in the smoothed frame time
const SMOOTH_START = 1000 / 60;
const FLOOR_FRAMES = 60;
const HOPELESS_MS = 200; // three counted frames in a row above this, at any resolution, give the picture up: the page would not answer
const HOPELESS_FRAMES = 3;

// Once the picture has given up on this machine it stays a drawing until the page is loaded again.
let tooSlow = false;

/**
 * The landing picture (spec black-hole-orb): the black hole, drawn live in WebGL, showing whether an agent works, something
 * waits for a person, or neither. It starts as the still drawing of the small mark, sized so its core stands where the live
 * core will; when the drawing module has loaded and drawn its first frame, a canvas takes over. It stays a drawing under
 * reduced motion, without WebGL, after a lost context and on a machine too slow for it. It stands still while out of sight.
 */
export function BlackHole({ state }: { state: HoleState }) {
  const box = useRef<HTMLDivElement>(null);
  const drawing = useRef<HoleDrawing | null>(null);
  const [draw, setDraw] = useState<"live" | "still">("still");

  const latest = useRef(state);
  useEffect(() => {
    latest.current = state;
    drawing.current?.set(state);
  }, [state]);

  useEffect(() => {
    const el = box.current;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!el || tooSlow || reduced?.matches) return;
    let alive = true;
    let canvas: HTMLCanvasElement | null = null;
    let raf = 0;
    let last: number | null = null;
    let seen = true;
    let scale = 1;
    let smooth = SMOOTH_START;
    let settled = 0;
    let floorSum = 0;
    let floorN = 0;
    let hopeless = 0;
    const cleanups: (() => void)[] = [];

    const shown = () => alive && seen && document.visibilityState === "visible";
    const stop = (giveUp: boolean) => {
      if (!alive) return;
      alive = false;
      if (giveUp) tooSlow = true;
      cancelAnimationFrame(raf);
      cleanups.forEach((f) => f());
      canvas?.remove();
      drawing.current = null;
      setDraw("still");
    };
    // A frame time over `SLOW_MS` lowers the resolution; at the floor a mean over `FLOOR_MEAN_MS` gives the picture up, and so do
    // `HOPELESS_FRAMES` frames in a row over `HOPELESS_MS`.
    const count = (ms: number) => {
      hopeless = ms > HOPELESS_MS ? hopeless + 1 : 0;
      if (hopeless >= HOPELESS_FRAMES) return stop(true);
      if (scale > FLOOR) {
        smooth += (Math.min(ms, SPIKE_MS) - smooth) * WEIGHT;
        if (++settled >= SETTLE && smooth > SLOW_MS) {
          scale = Math.max(FLOOR, scale * 0.8);
          drawing.current?.resize(scale);
          smooth = SMOOTH_START;
          settled = 0;
        }
      } else if (floorN < FLOOR_FRAMES) {
        floorSum += ms;
        if (++floorN === FLOOR_FRAMES && floorSum / FLOOR_FRAMES > FLOOR_MEAN_MS) stop(true);
      }
    };
    const tick = (ts: number) => {
      raf = 0;
      if (!shown()) return;
      raf = requestAnimationFrame(tick);
      if (last === null) drawing.current?.frame(0); // the first frame after a pause shows, but does not count
      else {
        count(ts - last);
        if (!alive) return;
        drawing.current?.frame((ts - last) / 1000);
      }
      last = ts;
    };
    const wake = () => {
      if (shown() && !raf) {
        last = null;
        raf = requestAnimationFrame(tick);
      } else if (!shown()) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    };

    import("../lib/blackHole")
      .then(({ createBlackHole }) => {
        if (!alive) return;
        if (reduced?.matches) return stop(false); // the setting was turned on before the drawing module arrived
        canvas = document.createElement("canvas");
        el.append(canvas);
        const hole = createBlackHole(canvas);
        hole.set(latest.current);
        hole.frame(0);
        drawing.current = hole;
        setDraw("live");

        const calm = () => { if (reduced?.matches) stop(false); }; // also when the setting changes while the page is open
        reduced?.addEventListener("change", calm);
        cleanups.push(() => reduced?.removeEventListener("change", calm));
        const lost = (e: Event) => { e.preventDefault(); stop(false); };
        canvas.addEventListener("webglcontextlost", lost);
        const aim = (e: PointerEvent) => {
          const b = el.getBoundingClientRect();
          hole.aim(((e.clientX - b.left) / b.width) * 2 - 1, ((e.clientY - b.top) / b.height) * 2 - 1);
        };
        const back = () => hole.aim(0, 0);
        const lift = (e: PointerEvent) => { if (e.pointerType !== "mouse") window.setTimeout(back, 900); };
        el.addEventListener("pointerdown", aim);
        el.addEventListener("pointermove", aim);
        el.addEventListener("pointerleave", back);
        el.addEventListener("pointercancel", back);
        el.addEventListener("pointerup", lift);
        const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => { hole.resize(scale); hole.frame(0); }); // setting the canvas size clears it
        sized?.observe(el);
        const seenBy = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver((entries) => {
          seen = entries[entries.length - 1].isIntersecting;
          wake();
        });
        seenBy?.observe(el);
        const themed = new MutationObserver(() => hole.theme());
        themed.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
        document.addEventListener("visibilitychange", wake);
        cleanups.push(() => {
          el.removeEventListener("pointerdown", aim);
          el.removeEventListener("pointermove", aim);
          el.removeEventListener("pointerleave", back);
          el.removeEventListener("pointercancel", back);
          el.removeEventListener("pointerup", lift);
          sized?.disconnect();
          seenBy?.disconnect();
          themed.disconnect();
          document.removeEventListener("visibilitychange", wake);
        });
        wake();
      })
      .catch(() => stop(false)); // no WebGL, or the shader would not compile
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
      cleanups.forEach((f) => f());
      canvas?.remove();
      drawing.current = null;
    };
  }, []); // starts once; later changes of `state` reach the picture through the effect above

  return (
    <div ref={box} className="black-hole" data-state={state} data-draw={draw} aria-hidden="true">
      <svg className={state === "work" ? "work" : undefined} viewBox="0 0 24 24" style={draw === "live" ? { visibility: "hidden" } : undefined}>
        <MarkDrawing size={56} working={state === "work"} sweep={false} />
      </svg>
    </div>
  );
}
