// A black hole drawn by following light (spec black-hole-orb, decision 3): a typed port of
// docs/superpowers/specs/assets/black-hole-orb/blackhole.js, cut to the natural palette, the Classic view and the states
// rest, work and wait. For every pixel a ray is bent by gravity (Schwarzschild, horizon radius 1) and collects the light of a
// thin disk of matter each time it crosses the disk; the upper arc is the far side of the disk, seen over the top.
// WebGL 1, no library. `createBlackHole` throws when WebGL is not available.

export type HoleState = "rest" | "work" | "wait";

/** What the component drives: all drawing code stays behind this. */
export interface HoleDrawing {
  /** Changes what the picture shows; it blends. */
  set(state: HoleState): void;
  /** The point of view, from the pointer: x and y in -1..1 (0 is straight on). */
  aim(x: number, y: number): void;
  /** Draws pixels for the box's current size times `scale` (1 is device pixel ratio up to 2). */
  resize(scale: number): void;
  /** Reads the theme again: the colours and the light or dark ground. */
  theme(): void;
  /** Advances the picture by `dt` seconds and draws one frame. */
  frame(dt: number): void;
}

const FRAGMENT = `precision highp float;
uniform vec2 size; uniform float time, tilt, turn, roll, power, ring, light, heat;
uniform vec3 core; uniform vec3 stops[5]; uniform vec4 clump[4]; // clump: x, z, strength, width
const float WIDE = 16.4, FRAME = .09, OUTER = 8.4, SHIFT = .6;
float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p, float wrap){ vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  float a = mod(i.y, wrap), b = mod(i.y + 1., wrap);
  return mix(mix(hash(vec2(i.x, a)), hash(vec2(i.x + 1., a)), f.x), mix(hash(vec2(i.x, b)), hash(vec2(i.x + 1., b)), f.x), f.y); }
// Streaks of matter: long along the orbit, fine across it. Inner orbits are faster, so two short-lived layers fade into each other.
float streaks(float r, float a, float age){
  float w = a - age * 2.6 * pow(r, -1.5); w = fract(w / 6.2831853);
  return noise(vec2(r * 3.1, w * 9.), 9.) * .45 + noise(vec2(r * 8.5 + 7., w * 14.), 14.) * .35 + noise(vec2(r * 21. + 3., w * 22.), 22.) * .2; }
// Colour from cool to hot. Heat falls with the distance and rises where matter comes towards us.
vec3 colour(float t){ t = clamp(t, 0., 1.) * 4.; vec3 c = mix(stops[0], stops[1], clamp(t, 0., 1.)); c = mix(c, stops[2], clamp(t - 1., 0., 1.)); c = mix(c, stops[3], clamp(t - 2., 0., 1.)); return mix(c, stops[4], clamp(t - 3., 0., 1.)); }
vec2 disk(vec3 p, vec3 v, out float t){ // light, cover, and t = place on the colour scale
  t = 0.; float r = length(p.xz); if (r < 2.2 || r > OUTER) return vec2(0.);
  float a = atan(p.z, p.x), T = 14., f1 = fract(time / T), f2 = fract(time / T + .5);
  float s = mix(streaks(r, a, f1 * T), streaks(r, a + 2., f2 * T), abs(2. * f1 - 1.));
  float body = smoothstep(2.3, 3.1, r) * smoothstep(OUTER, OUTER * .55, r);
  float speed = sqrt(.5 / max(r - 1., .6)); vec3 dir = vec3(-p.z, 0., p.x) / r;
  float shift = sqrt(max(1. - 1.5 / r, .05)) / (1. + speed * dot(dir, v) * .8); // matter that comes towards us is brighter
  t = mix((pow(3.1 / r, .75) * shift - .32) / .72 + (s - .5) * .35, (shift * sqrt(r / (r - .9)) - .62) / .85, SHIFT) + heat;
  float glow = pow(3.1 / r, 1.5) * smoothstep(.24, .82, s) * 3.6 * pow(shift, 2.6);
  float spots = 0.; for (int i = 0; i < 4; i++) { vec2 d = p.xz - clump[i].xy; spots += clump[i].z * exp(-dot(d, d) / clump[i].w); }
  t += min(spots, 1.) * 1.4;
  return vec2(glow * power * body + spots, clamp(body * (.25 + .75 * smoothstep(.2, .6, s)) + spots, 0., 1.)); }
void main(){
  vec2 uv = (gl_FragCoord.xy - .5 * size) / size.x * WIDE; float c = cos(roll), s = sin(roll); uv = mat2(c, -s, s, c) * uv;
  float b = length(uv);
  float ct = cos(tilt), st = sin(tilt), cy = cos(turn), sy = sin(turn);
  vec3 fwd = -vec3(ct * sy, st, ct * cy), right = vec3(cy, 0., -sy), up = cross(right, fwd);
  vec3 p = right * uv.x + up * uv.y - fwd * sqrt(max(170. - b * b, 1.)), v = fwd;
  vec3 h = cross(p, v); float h2 = dot(h, h), sum = 0., cover = 0., hits = 0., near = 99.; vec3 hue = vec3(0.), pull = -1.5 * h2 * p / pow(dot(p, p), 2.5), ball = vec3(clump[3].x, 0., clump[3].y);
  for (int i = 0; i < 150; i++) {
    float r = length(p); if (r < 1.02 || (r > 13.2 && i > 4 && dot(p, v) > 0.)) break;
    float dt = clamp(r * .11, .05, 1.1); if (abs(p.y) < 1.2 && r < 9.) dt = min(dt, .35);
    vec3 q = p, w = v, a = pull; p += v * dt + .5 * a * dt * dt; pull = -1.5 * h2 * p / pow(dot(p, p), 2.5); v += .5 * (a + pull) * dt;
    vec3 way = p - q; near = min(near, length(q + way * clamp(dot(ball - q, way) / dot(way, way), 0., 1.) - ball));
    if (q.y * p.y < 0.) { float g = dt * q.y / (q.y - p.y); g -= (q.y + w.y * g + .5 * a.y * g * g) / (w.y + a.y * g); // exact crossing, or a flat view of the disk shows dots
      vec3 x = q + w * g + .5 * a * g * g; float t; vec2 d = disk(x, normalize(v), t) * (dot(x, v) > 0. ? smoothstep(2.62, 2.74, b) : 1.); hue += (1. - cover) * (d.x + .001) * colour(t); sum += (1. - cover) * d.x; cover += (1. - cover) * d.y * .92; hits += 1.; if (cover > .98 || hits > 1.5) break; } // later images are thinner than a pixel; the rim below stands for them
  }
  float seed = clump[3].z * exp(-near * near / .045); sum += seed; cover = max(cover, min(seed, 1.)); hue += seed; // what waits is a small ball, seen from every side
  float edge = WIDE / size.x; // the rim is known exactly, so it is drawn smooth at any size
  float hole = smoothstep(2.6 + edge, 2.6 - edge, b);
  float w = max(.028, edge * .8), rim = exp(-pow((b - 2.63) / w, 2.)) * ring * (1. - cover);
  float L = 1. - exp(-(sum + rim) * 1.5);
  hue = (hue + rim * stops[3] * .8 + stops[1] * .0004) / (sum + rim * .8 + .0004 + .001 * step(.0001, cover));
  vec3 col; float alpha;
  if (light < .5) {
    col = min(hue, 1.) * L; alpha = max(L, hole);
    float halo = .2 * power * exp(-max(b - 2.6, 0.) * .95) * (1. - hole) * (1. - L); col += stops[1] * halo; alpha = max(alpha, halo);
  } else { // on white the hole is the darkest thing on the page
    float D = clamp(max(pow(L, .72), cover * .4), 0., 1.); float hb = hole * (1. - D);
    col = min(hue, 1.) * D + core * hb; alpha = D + hb;
    if (hole > .5) { col = mix(core, min(hue, 1.), smoothstep(.02, .7, L)); alpha = 1.; }
  }
  vec2 border = min(gl_FragCoord.xy, size - gl_FragCoord.xy) / size.y; float fade = smoothstep(0., FRAME, min(border.x, border.y)); // never cut off at the frame
  gl_FragColor = vec4(col, alpha) * fade;
}`;

type Rgb = [number, number, number];
const hex = (list: string): Rgb[] => list.split(" ").map((h) => [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255) as Rgb);

// The natural palette, from cool to hot. `light` is the same on white, where the pale colours would vanish; `work` is what
// the matter turns to while an agent works (on white its five stops are the three darkest, spread).
const REST = hex("D9583A F0AE93 FFF3EA CBDAFF 9DBDFF");
const REST_LIGHT = hex("A83C2A CC8468 8C9BB4 4F80DC 2458C8");
const WORK = hex("1C3FC0 2F6BFF 5E9BFF A9CCFF FFFFFF");
const WORK_LIGHT = [0, 1, 1, 2, 2].map((i) => WORK[i]);
const WARM = 0.17; // heat while the matter circles
const CHILL = -0.2; // and while it waits: dimmer and redder
const GREY = 0.25; // how much colour is left out while it waits

// Where the camera stands, view Classic: tilt is the height above the disk in radians.
const TILT = 0.15;
const ROLL = 0.2;
const SPOT_ANGLE = 2.02; // where the white spot stands while something waits
const CORE_FALLBACK: Rgb = [0.02, 0.04, 0.07];

const mixTo = (x: number, to: number, rate: number, dt: number) => x + (to - x) * (1 - Math.exp(-rate * dt));

export function createBlackHole(canvas: HTMLCanvasElement): HoleDrawing {
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: "high-performance" });
  if (!gl) throw new Error("WebGL is not available");
  const make = (type: number, src: string) => {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
    return s;
  };
  const prog = gl.createProgram()!;
  gl.attachShader(prog, make(gl.VERTEX_SHADER, "attribute vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }"));
  gl.attachShader(prog, make(gl.FRAGMENT_SHADER, FRAGMENT));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const at = gl.getAttribLocation(prog, "p");
  gl.enableVertexAttribArray(at);
  gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
  const locations = new Map<string, WebGLUniformLocation | null>();
  const u = (name: string) => {
    if (!locations.has(name)) locations.set(name, gl.getUniformLocation(prog, name));
    return locations.get(name)!;
  };

  let state: HoleState = "rest";
  let light = false;
  let core: Rgb = CORE_FALLBACK;
  let sinceChange = 0;
  let time = 20;
  let infall = 0;
  const live = { pace: 1, power: 1, ring: 0.75, work: 0, x: 0, y: 0, heat: WARM, grey: 0, spot: 0, spotR: 3.5, spotA: SPOT_ANGLE };
  const target = { x: 0, y: 0 };
  const stops = REST.map((c) => [...c] as Rgb);

  const theme = () => {
    const style = getComputedStyle(canvas);
    const n = parseInt(style.getPropertyValue("--hole-core").trim().slice(1), 16);
    core = Number.isNaN(n) ? CORE_FALLBACK : [n >> 16, (n >> 8) & 255, n & 255].map((v) => v / 255) as Rgb;
    light = document.documentElement.dataset.theme === "light";
  };
  const resize = (scale: number) => {
    const box = canvas.getBoundingClientRect();
    const k = Math.min(window.devicePixelRatio || 1, 2) * scale;
    canvas.width = Math.max(1, Math.round(box.width * k));
    canvas.height = Math.max(1, Math.round(box.height * k));
    gl.viewport(0, 0, canvas.width, canvas.height);
  };

  const step = (dt: number) => {
    const work = state === "work";
    const wait = state === "wait";
    sinceChange += dt;
    const to = (k: "pace" | "power" | "ring" | "work" | "heat" | "grey", v: number, rate: number) => { live[k] = mixTo(live[k], v, rate, dt); };
    to("pace", wait ? 0 : work ? 2.6 : 1, wait ? 2.2 : 1.6); // seen from outside, time stands still at the horizon
    to("power", wait ? 0.5 : work ? 1.3 : 1, 2);
    to("ring", wait ? 1.5 : 0.75, 2);
    to("work", work ? 1 : 0, 3);
    to("heat", wait ? CHILL : WARM, 2);
    to("grey", wait ? GREY : 0, 2);
    time += dt * live.pace;
    infall += dt * live.pace * 0.16;
    live.x = mixTo(live.x, target.x, 5, dt);
    live.y = mixTo(live.y, target.y, 5, dt);
    const goal = work ? (light ? WORK_LIGHT : WORK) : light ? REST_LIGHT : REST;
    stops.forEach((c, i) => c.forEach((v, j) => { c[j] = mixTo(v, goal[i][j], 3, dt); }));
    live.spot = mixTo(live.spot, wait ? 2.4 : 0, 3, dt);
    if (wait) {
      live.spotA = SPOT_ANGLE;
      live.spotR = 3.5 + 2.5 * Math.exp(-sinceChange * 2.2);
    }
  };

  const draw = () => {
    const clump: number[] = [];
    for (let i = 0; i < 3; i++) { // at work, clumps of matter spiral in
      const f = (infall + i / 3) % 1;
      const r = 7.4 - 5 * f ** 1.6;
      const a = i * 2.1 + 9 * f ** 1.5 + infall * 0.5;
      clump.push(r * Math.cos(a), r * Math.sin(a), live.work * 1.5 * Math.min(1, f * 6) * Math.min(1, (1 - f) * 6), 0.16 + (0.1 * r) / 7);
    }
    clump.push(live.spotR * Math.cos(live.spotA), live.spotR * Math.sin(live.spotA), live.spot, 0.24);
    gl.uniform2f(u("size"), canvas.width, canvas.height);
    const values: Record<string, number> = {
      time,
      tilt: Math.max(-1.5, Math.min(1.5, TILT + live.y * (live.y > 0 ? 0.5 : 0.3))),
      turn: live.x * 0.7,
      roll: ROLL - live.x * 0.1,
      power: live.power,
      ring: live.ring,
      light: light ? 1 : 0,
      heat: live.heat,
    };
    for (const k in values) gl.uniform1f(u(k), values[k]);
    gl.uniform3fv(u("core"), core);
    gl.uniform3fv(u("stops"), stops.flatMap((c) => { const g = c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11; return c.map((v) => v + (g - v) * live.grey); }));
    gl.uniform4fv(u("clump"), clump);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  theme();
  stops.forEach((c, i) => c.forEach((_, j) => { c[j] = (light ? REST_LIGHT : REST)[i][j]; })); // the first frame already has the theme's colours
  resize(1);
  return {
    set(next) {
      if (next === state) return;
      state = next;
      sinceChange = 0;
    },
    aim(x, y) {
      target.x = Math.max(-1, Math.min(1, x));
      target.y = Math.max(-1, Math.min(1, y));
    },
    resize,
    theme,
    frame(dt) {
      step(Math.min(dt, 0.1));
      draw();
    },
  };
}
