import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
// AC-30: DESIGN.md carries the amendment (the Orb sentences follow spec black-hole-orb, 2026-12-24). Six sentences follow the Linear look (app-layout-linear, landing-linear):
// two palettes, one sidebar, no pixel type, mono workspace titles, the Orb on the landing page and the Desk chat.
const flat = (s: string) => s.replace(/\*/g, "").replace(/\s+/g, " ");
const design = flat(readFileSync(new URL("../../DESIGN.md", import.meta.url), "utf8"));
const SENTENCES = [
  "There are two palettes for the whole app: Marine (dark, the default) and Schneeweiß (light), switched by Theme under More.",
  "Marine and Schneeweiß app-wide, one sidebar, amber reserved for 'a person must act' and warnings.",
  "The Orb, a black hole, stands for the agents.",
  "The Orb Colour Rule. The Orb is a black hole and its mark is drawn from it. At rest the matter takes the natural colours: white and blue on the side that comes towards us, dimmer and redder on the other (`--hole-1` to `--hole-5`, with a black core `--hole-core`). The whole matter takes the run colour only while an agent works; on the landing picture that is blue with bright clumps falling in, in the small mark a soft light that sweeps round the core. It is never amber: the left side is red so that it cannot be taken for the signal. The words beside the Orb, not the Orb, say that something waits for a person.",
  "The Orb never takes amber (see The Orb Colour Rule).",
  "Geist Pixel Square (`--font-pixel`) is no longer used by any screen; don't bring it back without a spec.",
  "**Page title** (Geist 600, 14.5px, −0.015em) in the page bar, the same on every page",
  "The serif is for text quoted from a source document (the evidence paper). Nothing else uses it.",
  "Mono is for IDs, code and the figures in table cells. A label, a page number, a state or a sentence is never set in mono for a \"technical\" feel.",
  "Glows are status light, not elevation: only the node that is working on Argus Progress glows, in the run colour, and the soft light round the black hole on the landing page. Nothing else glows.",
  "These elements make an ARP screen recognisable.",
  "The visual for ARP's agents: a black hole, with a black core, a ring of light, a disk of hot matter in front and its light bent over the top, drawn live in WebGL. It appears on the landing page only. At rest the matter circles slowly; while an agent works it is 2.6 times faster, blue, and three bright clumps spiral in; while something waits for a person it slows to a stop and one white spot stands in front of the core. Under reduced motion, without WebGL or on a machine too slow for it, it is a still drawing of the small mark.",
  "Solid ink = done, blue = now, amber = waiting on you, outlined = not started. Nothing in it moves.",
  "the run colour on such a page while a run goes. The tooltip of the page gives the numbers. The current row shows only its selection fill.",
  "the theme depends on it",
  "Don't use the run colour on the Orb or its mark except while an agent works.",
  "Don't animate a drawing while its status is unchanged, except the black hole on the landing page.",
  "# Design System: Agentic Research Platform",
  "### The Orb",
  "### Step squares",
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
