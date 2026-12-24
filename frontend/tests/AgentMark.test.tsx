// Spec black-hole-orb, slice 1: the black-hole mark (OrbMark), the agent mark that wraps it, the favicon and the colours; the line icons (linear-a-brand).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AgentMark } from "../src/components/AgentMark";
import { LineIcon } from "../src/components/LineIcon";
import { OrbMark } from "../src/components/OrbMark";
import { BLACK_HOLE_MARK } from "../src/lib/blackHoleMark";
import { LINE_ICONS } from "../src/lib/lineIcons";

const attrs = (html: string, name: string) => [...html.matchAll(new RegExp(` ${name}="([^"]*)"`, "g"))].map((m) => m[1]);

describe("OrbMark", () => {
  // spec black-hole-orb, slice 1
  const sizes = [16, 24, 56] as const;

  it("draws the black hole of blackHoleMark.ts: a core, the disk in front and the lower arc, in a square 24 box", () => {
    for (const [i, s] of sizes.entries()) {
      const html = renderToStaticMarkup(<OrbMark size={s} />);
      expect(html).toContain('viewBox="0 0 24 24"');
      expect(html).toContain(`width="${s}" height="${s}"`);
      expect(html).toContain('aria-hidden="true"');
      expect(html).toContain(`class="core" cx="12" cy="12" r="${[5.57, 4.95, 4.16][i]}"`);
      expect(html).toContain(`<path class="front" d="${BLACK_HOLE_MARK[s].front}"`);
      expect(html).toContain(`<path class="under" d="${BLACK_HOLE_MARK[s].under}"`);
    }
  });

  it("idle: red to blue matter, no run colour, no amber, no sweep", () => {
    const html = renderToStaticMarkup(<OrbMark size={24} />);
    expect(html).not.toMatch(/--arp-run|amber|--hi\b/);
    expect(html).not.toContain("sweep");
    for (const n of [1, 2, 3, 4, 5]) expect(html).toContain(`stop-color="var(--hole-${n})"`);
    expect(html).toContain('fill="var(--hole-core)"');
  });

  it("while working: class work, all matter in the run colour, one sweep of radius 13 and no matter gradient", () => {
    const html = renderToStaticMarkup(<OrbMark size={24} working />);
    expect(html).toMatch(/class="work"/);
    expect(html).toContain('fill="var(--arp-run)"');
    expect(html).not.toContain("--hole-1");
    expect(html.match(/<g class="sweep"/g)).toHaveLength(1);
    expect(html).toContain('<circle cx="23" cy="12" r="13"');
  });

  it("is an image only when it has a label", () => {
    const html = renderToStaticMarkup(<OrbMark size={24} label="Agent" />);
    expect(html).toContain('role="img" aria-label="Agent"');
    expect(html).not.toContain("aria-hidden");
  });

  it("gives every mask and gradient its own id, also with two marks on one page", () => {
    const html = renderToStaticMarkup(<><OrbMark size={16} /><OrbMark size={16} /></>);
    const ids = attrs(html, "id");
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("the favicon and the mark colours", () => {
  it("favicon.svg is the idle 16 px drawing: light colours, dark ones by media query, nothing that moves", () => {
    const svg = readFileSync("public/favicon.svg", "utf8");
    expect(svg).toContain('viewBox="0 0 24 24"');
    expect(svg.toUpperCase()).toContain("#A83C2A");
    expect(svg.slice(svg.indexOf("@media (prefers-color-scheme: dark)")).toUpperCase()).toContain("#D9583A");
    expect(svg).not.toMatch(/<script|<animate|@keyframes/);
  });

  it("index.css declares --hole-1 to --hole-5, --hole-core and --hole-sweep in both themes", () => {
    const css = readFileSync("src/index.css", "utf8");
    const dark = css.slice(css.indexOf(":root {"), css.indexOf(':root[data-theme="light"] {'));
    const light = css.slice(css.indexOf(':root[data-theme="light"] {'));
    const want = { dark: ["#D9583A", "#F0AE93", "#FFF3EA", "#CBDAFF", "#9DBDFF", "#000000", "#D6E6FF"], light: ["#A83C2A", "#CC8468", "#8C9BB4", "#4F80DC", "#2458C8", "#050A12", "#0B2A80"] };
    const names = ["--hole-1", "--hole-2", "--hole-3", "--hole-4", "--hole-5", "--hole-core", "--hole-sweep"];
    for (const [block, values] of [[dark, want.dark], [light, want.light]] as const) {
      names.forEach((n, i) => expect(block).toContain(`${n}: ${values[i]};`));
    }
  });
});

describe("AgentMark", () => {
  it("is an image named Agent unless the name is beside it", () => {
    expect(renderToStaticMarkup(<AgentMark size={24} />)).toMatch(/class="agent-mark" viewBox="0 0 24 24" width="24" height="24" role="img" aria-label="Agent"/);
    const named = renderToStaticMarkup(<AgentMark size={24} named />);
    expect(named).toContain('aria-hidden="true"');
    expect(named).not.toContain("role=");
  });
});

describe("LineIcon", () => {
  it("draws the base in ink2, the accent in ink, with the line at 1.5 px on screen", () => {
    const html = renderToStaticMarkup(<LineIcon name="Argus View" size={16} />);
    expect(html).toContain('stroke-width="2.25"');
    expect(html).toMatch(/<path d="M12 16.5V7.5" class="acc" stroke="var\(--arp-ink\)"/);
    expect(html).toContain('stroke="var(--arp-ink2)"');
    expect(renderToStaticMarkup(<LineIcon name="Argus View" size={24} />)).toContain('stroke-width="1.5"');
  });

  it("turns the accent amber only when lit, and always for the Waiting status icon", () => {
    expect(renderToStaticMarkup(<LineIcon name="Inbox" size={16} />)).not.toContain("amber");
    expect(renderToStaticMarkup(<LineIcon name="Inbox" size={16} lit />)).toContain('class="acc" stroke="var(--arp-amber)"');
    expect(renderToStaticMarkup(<LineIcon name="Waiting" size={16} />)).not.toContain("--arp-ink");
  });

  it("fills the Theme icon's half disc with the quiet ink", () => {
    expect(renderToStaticMarkup(<LineIcon name="Theme" size={16} />)).toMatch(/class="acc fl"[^>]*fill="var\(--arp-ink2\)"|fill="var\(--arp-ink2\)"[^>]*class="acc fl"/);
  });

  it("has an icon for every rail, workspace and status name", () => {
    for (const n of ["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub", "Home", "Inbox", "Companies", "Portfolios", "Agent ARP", "Search", "Theme", "Account", "Workspace pane", "Panel", "Collapse", "Waiting"]) {
      expect(Object.keys(LINE_ICONS)).toContain(n);
    }
  });
});
