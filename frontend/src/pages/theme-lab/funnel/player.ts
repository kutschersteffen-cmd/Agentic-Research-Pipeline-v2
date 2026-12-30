import { layDots, seeded, type Dot } from "./layout";
import { perDot, type FunnelNumbers } from "./funnelState";

/** What the player draws: the numbers of the run and, for each company read so far, whether it fits or needs a person. */
export type PlayerInput = { n: FunnelNumbers; fits: Map<string, boolean>; running: boolean };

type Stage = { into: number; goOn: number; dots: Dot[]; size: number; from?: ([number, number] | undefined)[] };

/** How long the dots fly into a stage, rest in it, and the ones that drop out fade. */
const FLY = 850, REST = 350, FADE = 450;
const clamp = (x: number) => Math.max(0, Math.min(1, x));
const ease = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const NEVER = 1e12;

/**
 * The funnel of a run, drawn on a canvas. It grows from left to right: stage 1 holds a dot for every company, in each stage the dots come in,
 * the ones that drop out turn grey and stay, the others move on, and only then the next stage is there. It never shows more than the run has
 * reached: the numbers it gets are the numbers of the page, so it needs no endpoint of its own.
 */
export class FunnelPlayer {
  private input: PlayerInput | null = null;
  private start = 0;
  private speed = 1;
  /** when the search ended, seen from the start of the movement; 0 if the page was opened after it */
  private searchEnd: number | null = null;
  private wasSearching = false;
  /** when each report was read, in the time of the movement */
  private reads: number[] = [];
  /** the companies read, in the order they became known: a dot keeps its company, whatever comes in later */
  private order: string[] = [];
  private per = 1;
  /** when each company that goes to the model came into stage 4 */
  private arrive: number[] = [];
  private geo: Stage[] = [];
  private geoKey = "";
  private frame = 0;
  private started = false;
  private settled = false;
  /** drawn as it stands, without the movement: reduced motion, or a run that has played already on this visit */
  private frozen = false;
  private drawable: boolean | null = null;

  private canvas: HTMLCanvasElement;
  private words: () => HTMLElement[];
  private still: () => boolean;
  private onSettled: () => void;

  constructor(canvas: HTMLCanvasElement, words: () => HTMLElement[], still: () => boolean, onSettled: () => void) {
    this.canvas = canvas; this.words = words; this.still = still; this.onSettled = onSettled;
  }

  /** Whether this browser can draw it: where it cannot (a test, an old browser) the page shows the numbers without the movement. */
  get canDraw(): boolean {
    this.drawable ??= !!this.canvas.getContext?.("2d");
    return this.drawable;
  }

  set(input: PlayerInput): void {
    this.take(input);
    if (input.running) { this.frozen = false; this.settled = false; }
    if (!this.canDraw) return this.showAll();
    if (!this.started) { this.started = true; this.start = performance.now(); this.speed = input.running ? 1 : 1.35; }
    this.kick();
  }

  /** The funnel as far as the run has come, with no movement. */
  showFinal(input: PlayerInput): void {
    this.take(input);
    this.frozen = true;
    this.started = true;
    this.showAll();
  }

  /** In dots, not companies: above the most dots a funnel holds, one dot stands for several companies. */
  private take({ n, fits, running }: PlayerInput): void {
    this.per = perDot(n.universe);
    const dots = (x: number) => Math.ceil(x / this.per), known = new Set(this.order);
    this.order = [...this.order.filter((id) => fits.has(id)), ...[...fits.keys()].filter((id) => !known.has(id))];
    this.input = { n: { ...n, universe: dots(n.universe), companies: dots(n.companies), withReport: dots(n.withReport), toModel: dots(n.toModel), read: dots(n.read), waiting: dots(n.waiting ?? 0) }, fits, running };
  }

  /** The size of the box changed. */
  redraw(): void {
    if (this.input) this.draw(this.frozen);
  }

  /** "Show it again": the movement from the start, with the numbers as they are now. */
  replay(): void {
    this.start = performance.now();
    this.speed = 1.35;
    this.searchEnd = 0;
    this.wasSearching = false;
    this.reads = [];
    this.arrive = [];
    this.geoKey = "";
    this.settled = false;
    this.frozen = false;
    this.kick();
  }

  stop(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
  }

  /** Every stage with its words, no movement. */
  private showAll(): void {
    this.words().forEach((w) => { w.style.opacity = ""; });
    this.draw(true);
  }

  private kick(): void {
    if (!this.frame) this.frame = requestAnimationFrame(() => { this.frame = 0; this.draw(false); });
  }

  /** The stages laid out for this size and these numbers; made again only when one of them changes. */
  private layout(width: number, height: number): Stage[] {
    const { n } = this.input!, most = Math.min(n.withReport, n.toModel + (n.waiting ?? 0)); // stage 4 has room for the ones that still wait, so its dots stay where they are
    const key = [n.universe, n.companies, n.withReport, n.searching ? -1 : most, width, height].join();
    if (key === this.geoKey) return this.geo;
    this.geoKey = key;
    const column = width / 5;
    const plan: [number, number][] = [
      [n.universe, n.companies], [n.companies, n.withReport], [n.withReport, n.searching ? n.withReport : most],
      ...(n.searching ? [] : [[most, most], [most, Math.ceil(most * 0.4)]] as [number, number][]),
    ];
    const stages: Stage[] = plan.map(([into, goOn], i) => {
      if (!into) return { into, goOn, dots: [], size: 4 };
      const lay = layDots(into, goOn, column * 0.94, height, n.universe);
      const dots = lay.dots.map((d) => ({ ...d, x: d.x + i * column + column * 0.03, y: height / 2 + d.y }));
      if (i === 3) dots.sort((a, b) => a.x - b.x);
      return { into, goOn, dots, size: Math.max(1.8, Math.min(6, lay.size * 0.7)) };
    });
    // who flies where: the dots in front stay in front
    const front = (dots: Dot[], count: number) => [...dots.slice(0, count).keys()].sort((a, b) => dots[b].x - dots[a].x || dots[a].y - dots[b].y);
    stages.forEach((stage, i) => {
      const before = stages[i - 1];
      if (!before || i === 4) return;
      const from = front(before.dots, stage.into), to = front(stage.dots, stage.into);
      stage.from = [];
      to.forEach((target, m) => { stage.from![target] = [from[m], m / Math.max(1, stage.into - 1)]; });
    });
    return (this.geo = stages);
  }

  private draw(final: boolean): void {
    const input = this.input, canvas = this.canvas, parent = canvas.parentElement;
    if (!input || !parent) return;
    const width = parent.clientWidth, height = parent.clientHeight;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    const ctx = this.canDraw ? canvas.getContext("2d") : null;
    if (!ctx || !width || !height) return;
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const { n, running } = input;
    const rest = final || this.frozen || this.still();
    const style = getComputedStyle(parent);
    const blue = style.getPropertyValue("--arp-run").trim() || "#2A4FB0", grey = style.getPropertyValue("--arp-ink3").trim() || "#8B94A7";
    const now = rest ? 1e9 : (performance.now() - this.start) * this.speed;

    // when each stage starts: its dots fly in, rest, the ones that drop out fade, then the next stage comes
    if (n.searching) this.searchEnd = null;
    else if (this.searchEnd === null) this.searchEnd = rest || !this.wasSearching ? 0 : now;
    this.wasSearching = n.searching;
    const hold = FLY + REST;
    const enter = [0, hold + FADE, 2 * (hold + FADE), NEVER, NEVER];
    const leave = [hold, enter[1] + hold, Math.max(enter[2] + hold, this.searchEnd ?? 0)];
    if (!n.searching) enter[3] = leave[2] + FADE;
    const modelStart = enter[3] + hold;
    // reports read since the last picture get their moment; many at once go one after the other
    if (!n.searching) {
      if (this.reads.length > n.read) this.reads.length = n.read;
      if (this.arrive.length > n.toModel) this.arrive.length = n.toModel;
      while (this.arrive.length < n.toModel) this.arrive.push(rest ? 0 : Math.max(now, enter[3]));
      const fresh = n.read - this.reads.length;
      const gap = running ? Math.min(60, 240 / Math.max(1, fresh)) : Math.min(40, 1500 / Math.max(1, fresh));
      const first = Math.max(now, modelStart);
      for (let j = 0; j < fresh; j++) this.reads.push(rest ? 0 : Math.max(first + j * gap, this.arrive[this.reads.length] + hold));
    }
    enter[4] = n.searching ? NEVER : this.reads.length ? this.reads[0] : n.needYou ? modelStart : NEVER;

    const stages = this.layout(width, height);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    let moving = false;
    const dot = (x: number, y: number, size: number, fill: string, alpha: number) => {
      if (alpha <= 0.01) return;
      ctx.globalAlpha = alpha; ctx.fillStyle = fill; ctx.beginPath(); ctx.arc(x, y, size / 2, 0, 7); ctx.fill();
    };

    stages.forEach((stage, i) => {
      if (i === 4) return;
      const t = now - enter[i];
      if (t < 0) { if (enter[i] < NEVER / 10) moving = true; return; }
      if (t < FLY + 20) moving = true;
      const fade = i < 3 ? clamp((now - leave[i]) / FADE) : 0;
      const known = i < 2 || !n.searching;
      const next = i < 2 ? now - enter[i + 1] : !n.searching && i === 2 ? now - enter[3] : -1;
      if (i < 3 && known && (fade < 1 || next < FLY)) moving = true;
      const before = stages[i - 1];
      stage.dots.forEach((d, k) => {
        let x = d.x, y = d.y, alpha = 1, fill = blue, size = stage.size;
        if (i === 3 && k >= n.toModel) return; // not known yet: it waits in stage 3
        const t = now - (i === 3 ? this.arrive[k] : enter[i]);
        if (i === 3 && t < FLY + 20) moving = true;
        if (before && stage.from) {
          const [origin, delay] = stage.from[k] ?? [0, 0];
          const u = ease((t - delay * FLY * 0.45) / (FLY * 0.55));
          if (u <= 0) return;
          const a = before.dots[origin];
          x = a.x + (x - a.x) * u; y = a.y + (y - a.y) * u; size = before.size + (size - before.size) * u;
        } else if (!i) alpha = clamp((t - seeded(k + 1) * 400) / 350);
        if (i < 3) {
          if (known && k >= stage.goOn) { if (fade > 0.5) fill = grey; alpha *= fade > 0.5 ? 0.3 + 0.25 * (fade - 0.5) * 2 : 1 - 1.4 * fade; }
          else if (i === 2 && !n.searching && k >= n.toModel) { if (running && !rest) { alpha = 0.55 + 0.45 * (0.5 + 0.5 * Math.sin(now / 260 - (x / width) * 30)); moving = true; } }
          else if (known && next >= 0) alpha *= 1 - 0.42 * clamp(next / 500);
          else if (i === 2 && !known && t > FLY && !rest && running) { alpha = 0.55 + 0.45 * (0.5 + 0.5 * Math.sin(now / 260 - (x / width) * 30)); moving = true; }
        } else {
          const when = this.reads[k];
          if (when === undefined || now < when) {
            fill = grey; alpha = 0.85;
            if (running && k < n.read + 4 && k >= n.read) { fill = blue; alpha = rest ? 1 : 0.65 + 0.35 * Math.sin(now / 220); if (!rest) moving = true; }
          } else alpha = 0.58 + 0.42 * (1 - clamp((now - when) / 500));
        }
        dot(x, y, size, fill, alpha);
      });
    });
    // stage 5: each report read flies in; the ones that fit keep their colour, the others turn grey
    const last = stages[4], model = stages[3];
    if (!n.searching && last && model && n.toModel) {
      let kept = 0, dropped = 0;
      this.reads.forEach((when, j) => {
        const fits = input.fits.get(this.order[j * this.per]) ?? false, to = last.dots[fits ? kept++ : last.into - 1 - dropped++], from = model.dots[j];
        if (!to || !from) return;
        if (now < when) { moving = true; return; }
        const w = now - when, u = ease(w / 700);
        if (w < 1200) moving = true;
        const turn = clamp((w - 650) / 450);
        dot(from.x + (to.x - from.x) * u, from.y + (to.y - from.y) * u, model.size + (last.size - model.size) * u, fits || turn < 0.5 ? blue : grey, fits ? 1 : turn < 0.5 ? 1 - turn : 0.5);
      });
    }
    ctx.globalAlpha = 1;
    // the words of a stage come with its dots
    this.words().forEach((w, i) => { w.style.opacity = String(clamp((now - enter[i] - (i ? 250 : 0)) / 350)); });
    if (moving || (running && !rest)) this.kick();
    else if (!this.settled && !n.searching && !running) { this.settled = true; this.onSettled(); }
  }
}
