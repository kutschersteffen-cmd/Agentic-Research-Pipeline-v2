import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
// AC-30: DESIGN.md carries the amendment. Six sentences follow the Linear look (app-layout-linear, landing-linear):
// two palettes, one sidebar, no pixel type, mono workspace titles, the Orb on the landing page and the Desk chat.
const flat = (s: string) => s.replace(/\*/g, "").replace(/\s+/g, " ");
const design = flat(readFileSync(new URL("../../DESIGN.md", import.meta.url), "utf8"));
const SENTENCES = [
  "There are two palettes for the whole app: Marine (dark, the default) and Schneeweiß (light), switched by the theme button in the sidebar footer.",
  "Marine and Schneeweiß app-wide, one sidebar, amber reserved for 'a person must act' and warnings.",
  "The Orb, drawn in flat ink lines, stands for the agents.",
  "The Orb and its mark are flat lines in the inks (`--arp-ink`, `--arp-ink2`, `--arp-ink3`). The run colour appears only while an agent works: the landing Orb's agent dots and `x` arcs, the small mark's core and agent dot. It is never amber and never a glow.",
  "The Orb never takes amber (see The Orb Colour Rule).",
  "Geist Pixel Square (`--font-pixel`) is no longer used by any screen; don't bring it back without a spec.",
  "Workspace and screen titles (Geist Mono 600, 40px, line-height 1, −0.02em), beside the workspace drawing.",
  "The serif is for text quoted from a source document (the evidence paper). Nothing else uses it.",
  "Mono is for IDs, labels, counts, state and the workspace titles. Never set a sentence of prose in mono for a \"technical\" feel.",
  "Glows are status light, not elevation: a start card or process panel that runs or waits, its figure area and the lit part of its drawing glow in the status colour. Nothing else glows.",
  "Five elements",
  "The visual for ARP's agents: a flat SVG Orb of concentric broken rings and a tick ring in the inks, assembling from the centre when the page opens. It appears on the landing page only. Under reduced motion it is still. Never draw streams into or out of it.",
  "Processes and steps are shown as a rail of 10px segments, 3px apart: solid ink = done, blue and flowing = running, amber and breathing = waiting on you, red = failed, outlined = idle, dashed = unknown or planned. Under reduced motion nothing flows or breathes.",
  "The lit element is out of place while lit (lifted or taller) and moves once, in 850ms, when the status changes. Nothing else in a drawing moves.",
  "the theme depends on it",
  "Don't use the run colour on the Orb or its mark except while an agent works.",
  "Don't animate a drawing while its status is unchanged.",
  "# Design System: Agentic Research Platform",
  "### The Orb",
  "### Status Rail",
];
test("ac30_design_md_amendment", () => {
  for (const t of SENTENCES) assert.ok(design.includes(flat(t)), t);
  for (const t of ["in light and dark", "the landing animation's orb glow", "in both themes", "both themes depend on it"]) assert.ok(!design.includes(t), t);
});

const src = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
test("pixel_font_self_hosted", () => {
  const css = src("../src/index.css");
  assert.match(css, /@font-face \{\s*font-family: "Geist Pixel Square";\s*src: url\("\.\/assets\/fonts\/GeistPixel-Square\.woff2"\) format\("woff2"\);[^}]*font-display: swap;/);
  assert.equal(readFileSync(new URL("../src/assets/fonts/GeistPixel-Square.woff2", import.meta.url)).length, 28540);
  assert.match(src("../src/assets/fonts/LICENSE.txt"), /SIL Open Font License/);
});
test("ac10_tab_title_and_no_theme_script", () => {
  const html = src("../index.html");
  assert.match(html, /<title>Agentic Research Platform<\/title>/);
  assert.doesNotMatch(html, /arp\.theme|data-theme|dataset\.theme/);
});
