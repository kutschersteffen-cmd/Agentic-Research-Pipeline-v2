// A black hole drawn by following light. For every pixel a ray is bent by gravity (Schwarzschild, horizon radius 1) and
// collects the light of a thin disk of matter each time it crosses the disk. The upper arc is the far side of the disk, seen over the top.
const FRAGMENT = `precision highp float;
uniform vec2 size, aim; uniform float wide, frame, time, tilt, turn, roll, outer, power, ring, hush, light, px;
uniform vec3 ink, run, soft; uniform float work; uniform vec3 stops[5]; uniform float tone, heat, byShift, swirl; uniform vec4 clump[4]; // x, z, strength, width
float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p, float wrap){ vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  float a = mod(i.y, wrap), b = mod(i.y + 1., wrap);
  return mix(mix(hash(vec2(i.x, a)), hash(vec2(i.x + 1., a)), f.x), mix(hash(vec2(i.x, b)), hash(vec2(i.x + 1., b)), f.x), f.y); }
// Streaks of matter: long along the orbit, fine across it. Inner orbits are faster, so two short-lived layers fade into each other.
float streaks(float r, float a, float age){
  float w = a - age * 2.6 * pow(r, -1.5); w = fract(w / 6.2831853);
  return noise(vec2(r * 3.1, w * 9.), 9.) * .45 + noise(vec2(r * 8.5 + 7., w * 14.), 14.) * .35 + noise(vec2(r * 21. + 3., w * 22.), 22.) * .2; }
// Colour from cool to hot. Heat falls with the distance and rises where matter comes towards us; byShift = 1 uses that motion alone.
vec3 colour(float t){ t = clamp(t, 0., 1.) * 4.; vec3 c = mix(stops[0], stops[1], clamp(t, 0., 1.)); c = mix(c, stops[2], clamp(t - 1., 0., 1.)); c = mix(c, stops[3], clamp(t - 2., 0., 1.)); return mix(c, stops[4], clamp(t - 3., 0., 1.)); }
float wheel(float a, float r){ return fract(a / 6.2831853 + r * .11 - time * .035); }
vec2 disk(vec3 p, vec3 v, out float t){ // light, cover, and t = place on the colour scale
  t = 0.; float r = length(p.xz); if (r < 2.2 || r > outer) return vec2(0.);
  float a = atan(p.z, p.x), T = 14., f1 = fract(time / T), f2 = fract(time / T + .5);
  float s = mix(streaks(r, a, f1 * T), streaks(r, a + 2., f2 * T), abs(2. * f1 - 1.));
  float body = smoothstep(2.3, 3.1, r) * smoothstep(outer, outer * .55, r);
  float speed = sqrt(.5 / max(r - 1., .6)); vec3 dir = vec3(-p.z, 0., p.x) / r;
  float shift = sqrt(max(1. - 1.5 / r, .05)) / (1. + speed * dot(dir, v) * .8); // matter that comes towards us is brighter
  t = mix((pow(3.1 / r, .75) * shift - .32) / .72 + (s - .5) * .35, (shift * sqrt(r / (r - .9)) - .62) / .85, byShift) + heat;
  float glow = pow(3.1 / r, 1.5) * smoothstep(.24, .82, s) * 3.6 * pow(shift, 2.6);
  float spots = 0.; for (int i = 0; i < 4; i++) { vec2 d = p.xz - clump[i].xy; spots += clump[i].z * exp(-dot(d, d) / clump[i].w); }
  t = mix(t + min(spots, 1.) * 1.4, wheel(a, r), swirl); // swirl = 1 runs the colours round the disk in a spiral
  return vec2(glow * power * body + spots, clamp(body * (.25 + .75 * smoothstep(.2, .6, s)) * hush + spots, 0., 1.)); }
void main(){
  vec2 uv = (gl_FragCoord.xy - .5 * size) / size.x * wide + aim; float c = cos(roll), s = sin(roll); uv = mat2(c, -s, s, c) * uv;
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
      vec3 x = q + w * g + .5 * a * g * g; float t; vec2 d = disk(x, normalize(v), t) * (dot(x, v) > 0. ? smoothstep(2.62, 2.74, b) : 1.); hue += (1. - cover) * (d.x + .001) * colour(light > .5 && b > 2.6 && byShift + swirl < .5 ? min(t * .75, .62) : t); sum += (1. - cover) * d.x; cover += (1. - cover) * d.y * .92; hits += 1.; if (cover > .98 || hits > 1.5) break; } // later images are thinner than a pixel; the rim below stands for them
  }
  float seed = clump[3].z * exp(-near * near / .045); sum += seed; cover = max(cover, min(seed, 1.)); hue += seed; // what waits is a small ball, seen from every side
  float edge = px * wide / size.x; // the rim is known exactly, so it is drawn smooth at any size
  float hole = smoothstep(2.6 + edge, 2.6 - edge, b);
  float w = max(.028, edge * .8), rim = exp(-pow((b - 2.63) / w, 2.)) * ring * (1. - cover);
  float L = 1. - exp(-(sum + rim) * 1.5);
  hue = (hue + rim * stops[3] * .8 + stops[1] * .0004) / (sum + rim * .8 + .0004 + .001 * step(.0001, cover));
  vec3 around = colour(wheel(atan(uv.y, uv.x), b)); // the light the disk throws on its surroundings
  hue = mix(hue, hue * 1.12 + pow(L, 6.) * .3, swirl);
  vec3 col; float alpha;
  if (light < .5) {
    vec3 tint = mix(ink, run, work * (1. - smoothstep(.72, 1., L) * .75)); tint = mix(tint, min(hue, 1.), tone);
    col = tint * L; alpha = max(L, hole);
    float halo = tone * mix(.2, .5, swirl) * power * exp(-max(b - 2.6, 0.) * mix(.95, .6, swirl)) * (1. - hole) * (1. - L); col += mix(stops[1], around, swirl) * halo; alpha = max(alpha, halo);
  } else { // on white the matter is ink, and the hole is the darkest thing on the page
    float D = clamp(max(pow(L, .72), cover * .4), 0., 1.); vec3 matter = mix(soft, mix(ink * .55 + soft * .45, run, work * .85), smoothstep(.05, .75, L)); matter = mix(matter, min(hue, 1.), tone);
    vec3 over = matter * D; float hb = hole * (1. - D); col = over + ink * .55 * hb; alpha = D + hb;
    float halo = swirl * .3 * power * exp(-max(b - 2.6, 0.) * .6) * (1. - hole) * (1. - alpha); col += around * halo; alpha += halo;
    if (hole > .5) { float g = smoothstep(.02, .7, L); col = mix(ink * .55, mix(vec3(.82, .87, .92), mix(run, vec3(1.), .55), work * .7), g); col = mix(col, mix(ink * .55, min(hue, 1.), g), tone); alpha = 1.; }
  }
  vec2 border = min(gl_FragCoord.xy, size - gl_FragCoord.xy) / size.y; float fade = smoothstep(0., frame, min(border.x, border.y)); // never cut off at the frame
  gl_FragColor = vec4(col, alpha) * fade;
}`;
const hex = (list) => list.split(' ').map((h) => [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255));
// Each palette runs from cool to hot. `work` is what it turns to while an agent works, `grey` how much colour is left out while it waits.
const PALETTES = {
  ink: { tone: 0, rest: hex('EAF1F7 EAF1F7 EAF1F7 EAF1F7 EAF1F7') },
  // The colours of glowing matter from about 2,000 to 30,000 kelvin. On white the pale ones would vanish, so there they are darker.
  natural: { tone: 1, byShift: .6, rest: hex('D9583A F0AE93 FFF3EA CBDAFF 9DBDFF'), light: hex('A83C2A CC8468 8C9BB4 4F80DC 2458C8'), work: hex('1C3FC0 2F6BFF 5E9BFF A9CCFF FFFFFF'), warm: .17, chill: -.2, grey: .25 },
  hot: { tone: 1, rest: hex('5A0F06 D0380C FF8B24 FFD07A FFF7E8'), work: hex('12236B 2B5CE0 5FA2FF B9DDFF FFFFFF'), chill: -.24, grey: 0 },
  blue: { tone: 1, rest: hex('0B1C5C 1D49C2 2F86F5 6FCBFF E9FAFF'), work: hex('1238B0 1F7BFF 35C3FF A6F0FF FFFFFF'), chill: -.05, grey: .85 },
  spectrum: { tone: 1, byShift: 1, rest: hex('F0245E FF7A2F FFD85C 2FD6C3 4A6BFF'), work: hex('12236B 2B5CE0 5FA2FF B9DDFF FFFFFF'), chill: 0, grey: .8 },
  vivid: { tone: 1, swirl: 1, rest: hex('FF1F8F FF8A1F 12E0A0 2F6BFF FF1F8F'), work: hex('2F5BFF 12D0FF 7A4DFF 1FA0FF 2F5BFF'), chill: 0, grey: .85 },
};
// Where the camera stands. tilt: height above the disk in radians, wide: how much of space fits in the picture, x and y: what it aims at, frame: how softly the picture ends.
const VIEWS = {
  classic: { tilt: .15, roll: .2, wide: 16.4, x: 0, y: 0, frame: .09, spot: 2.02 },
  edge: { tilt: .02, roll: 0, wide: 15.6, x: 0, y: 0, frame: .09, spot: 2.02 },
  above: { tilt: 1.32, roll: .2, wide: 21.5, x: 0, y: 0, frame: .09, spot: 2.02 },
  below: { tilt: -.55, roll: -.35, wide: 18, x: 0, y: 0, frame: .09, spot: 2.02 },
  close: { tilt: .09, roll: .3, wide: 7.6, x: 1.9, y: .5, frame: .3, spot: 1.25 },
};
const CLOSE_LIGHT = { ...VIEWS.close, wide: 10.6, x: 1.7, y: 0, frame: .12 }; // on white a cut-off black disk would leave a grey edge, so all of it stays in the picture
const ROUTE = ['classic', 'above', 'close', 'edge', 'below'];
const mixTo = (x, to, rate, dt) => x + (to - x) * (1 - Math.exp(-rate * dt));

class BlackHole {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = this.gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: 'high-performance' });
    if (!gl) throw new Error('WebGL is not available');
    const make = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
    const prog = gl.createProgram();
    gl.attachShader(prog, make(gl.VERTEX_SHADER, 'attribute vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }')); gl.attachShader(prog, make(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    this.u = new Proxy({}, { get: (m, k) => (m[k] ??= gl.getUniformLocation(prog, k)) });
    Object.assign(this, { view: 'classic', cam: { ...VIEWS.classic }, from: null, move: 1, moveTime: 1.8, flying: false, hold: 0, onview: null, palette: 'ink', tone: 0, byShift: 0, swirl: 0, chill: 0, grey: 0, stops: PALETTES.ink.rest.map((c) => [...c]), state: 'rest', still: false, t: 0, time: 20, pace: 1, power: 1, ring: .75, hush: 1, work: 0, age: 0, mx: 0, my: 0, x: 0, y: 0, detail: 1, spot: { s: 0, r: 3.4, a: 2.5 }, infall: 0, fall: 0, slow: 0 });
    this.listen(); this.resize(); this.colours();
  }
  /** The mouse, or a finger, moves the point of view. That changes how the light bends round the hole. */
  listen() {
    const c = this.canvas; c.style.touchAction = 'pan-y';
    const look = (e) => { const b = c.getBoundingClientRect(); this.mx = Math.max(-1, Math.min(1, ((e.clientX - b.left) / b.width) * 2 - 1)); this.my = Math.max(-1, Math.min(1, ((e.clientY - b.top) / b.height) * 2 - 1)); };
    const back = () => { this.mx = this.my = 0; };
    c.addEventListener('pointerdown', look); c.addEventListener('pointermove', look);
    c.addEventListener('pointerleave', back); c.addEventListener('pointercancel', back);
    c.addEventListener('pointerup', (e) => { if (e.pointerType !== 'mouse') setTimeout(back, 900); });
  }
  colours() {
    const s = getComputedStyle(this.canvas), rgb = (k) => { const n = parseInt(s.getPropertyValue(k).trim().slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255].map((v) => v / 255); };
    this.col = { ink: rgb('--arp-ink'), run: rgb('--arp-run'), soft: rgb('--arp-soft') }; this.light = s.colorScheme.includes('light') ? 1 : 0;
    if (this.view === 'close') this.look('close', .6);
  }
  resize() {
    const b = this.canvas.getBoundingClientRect(), k = Math.min(devicePixelRatio || 1, 2) * this.detail;
    this.canvas.width = Math.max(1, Math.round(b.width * k)); this.canvas.height = Math.max(1, Math.round(b.height * k));
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
  }
  set(state) {
    if (state === this.state) return;
    if (state === 'done') this.fall = 0;
    this.state = state; this.t = 0;
  }
  paint(name) { this.palette = name; }
  /** Moves the camera. It starts from where it is now, so a move can be interrupted. */
  look(name, seconds = 1.8) { this.view = name; this.from = { ...this.cam }; this.move = 0; this.moveTime = seconds; this.hold = 0; this.onview?.(name); }
  /** A slow flight through all points of view. It rests while a person has to decide. */
  fly(on) { this.flying = on; this.hold = on ? 9 : 0; }
  goal() { return this.view === 'close' && this.light ? CLOSE_LIGHT : VIEWS[this.view]; }
  camera(dt) {
    if (this.still) { Object.assign(this.cam, this.goal()); this.move = 1; return; }
    if (this.move < 1) {
      this.move = Math.min(1, this.move + dt / this.moveTime); const m = this.move, e = m * m * m * (m * (m * 6 - 15) + 10), to = this.goal();
      for (const k in to) this.cam[k] = this.from[k] + (to[k] - this.from[k]) * e;
    } else if (this.flying && this.state !== 'wait' && this.state !== 'done' && (this.hold += dt) > 2.5) this.look(ROUTE[(ROUTE.indexOf(this.view) + 1) % ROUTE.length], 6);
  }
  replay() { if (!this.still) this.age = 0; }
  step(dt) {
    const { state, still } = this, work = state === 'work', wait = state === 'wait' || state === 'done';
    const to = (k, v, rate) => { this[k] = still ? v : mixTo(this[k], v, rate, dt); };
    this.t += dt; this.age += dt; this.camera(dt);
    to('pace', wait ? 0 : work ? 2.6 : 1, wait ? 2.2 : 1.6); // seen from outside, time stands still at the horizon
    to('power', wait ? .5 : work ? 1.3 : 1, 2); to('ring', wait ? 1.5 : .75, 2); to('work', work ? 1 : 0, 3);
    if (!still) { this.time += dt * this.pace; this.infall += dt * this.pace * .16; }
    to('x', this.mx, 5); to('y', this.my, 5);
    const pal = PALETTES[this.palette], goal = (work && pal.work && (this.light && !pal.swirl ? [0, 1, 1, 2, 2].map((i) => pal.work[i]) : pal.work)) || (this.light && pal.light) || pal.rest;
    to('tone', pal.tone, 6); to('byShift', pal.byShift ?? 0, 6); to('swirl', pal.swirl ?? 0, 6); to('chill', wait ? pal.chill ?? 0 : pal.warm ?? 0, 2); to('grey', wait ? pal.grey ?? 0 : 0, 2);
    this.stops.forEach((c, i) => c.forEach((v, j) => { c[j] = still ? goal[i][j] : mixTo(v, goal[i][j], 3, dt); }));
    const spot = this.spot;
    if (state === 'done') { this.fall += dt; const f = Math.min(1, this.fall / 1.3); spot.r = 3.5 - 2.4 * f * f; spot.a += dt * (1 + 5 * f); spot.s = 2.4 * (1 - f ** 6); }
    else { spot.s = still ? (wait ? 2.4 : 0) : mixTo(spot.s, wait ? 2.4 : 0, 3, dt); if (wait) { spot.a = this.cam.spot; spot.r = still ? 3.5 : 3.5 + 2.5 * Math.exp(-this.t * 2.2); } }
  }
  draw() {
    const { gl, u, spot, cam } = this, e = this.still ? 1 : 1 - (1 - Math.min(1, this.age / 2.4)) ** 4, clump = [];
    for (let i = 0; i < 3; i++) { // at work, clumps of matter spiral in
      const f = (this.infall + i / 3) % 1, r = 7.4 - 5 * f ** 1.6, a = i * 2.1 + 9 * f ** 1.5 + this.infall * .5;
      clump.push(r * Math.cos(a), r * Math.sin(a), this.work * 1.5 * Math.min(1, f * 6) * Math.min(1, (1 - f) * 6), .16 + .1 * r / 7);
    }
    clump.push(spot.r * Math.cos(spot.a), spot.r * Math.sin(spot.a), spot.s, .24);
    gl.uniform2f(u.size, this.canvas.width, this.canvas.height);
    gl.uniform2f(u.aim, cam.x, cam.y);
    const values = { time: this.time, wide: cam.wide, frame: cam.frame, tilt: Math.max(-1.5, Math.min(1.5, cam.tilt + (1 - e) * 1.1 + this.y * (this.y > 0 ? .5 : .3))), turn: this.x * .7, roll: cam.roll - this.x * .1, outer: 2.4 + 6 * e, power: this.power * e, ring: this.ring * e, hush: this.hush, light: this.light, px: 1, work: this.work, tone: this.tone, byShift: this.byShift, swirl: this.swirl, heat: this.chill };
    for (const k in values) gl.uniform1f(u[k], values[k]);
    for (const k in this.col) gl.uniform3fv(u[k], this.col[k]);
    gl.uniform3fv(u.stops, this.stops.flatMap((c) => { const g = c[0] * .3 + c[1] * .59 + c[2] * .11; return c.map((v) => v + (g - v) * this.grey); }));
    gl.uniform4fv(u.clump, clump);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  /** Slow devices draw fewer pixels, so the motion stays smooth. */
  adapt(dt) {
    this.slow = mixTo(this.slow, dt > .026 ? 1 : 0, 1.2, dt);
    if (this.slow > .75 && this.detail > .5) { this.detail *= .8; this.slow = 0; this.resize(); }
  }
}
