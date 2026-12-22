import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DRAWING_IDS, drawing } from "../src/lib/workspaceDrawing.ts";

// Expressive UI Orb, slice 2: the start page (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md).
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");

test("eo_ac73_one_accent_on_the_top_face", () => {
  for (const id of DRAWING_IDS) {
    for (const acc of ["now", "wait"] as const) {
      const shapes = drawing(id, acc);
      const top = shapes.filter((s) => s.accent);
      assert.equal(top.length, 1, `${id} ${acc}`);
      assert.equal(top[0].part, "top", `${id} ${acc}`);
      assert.ok(shapes.some((s) => s.lit), `${id} ${acc}: side faces move with it`);
    }
    assert.ok(drawing(id, null).every((s) => !s.accent && !s.lit && s.part !== "extra"), id);
  }
});

test("eo_drawing_only_the_status_part_moves", () => {
  // Out vs in: the shapes that change are the status part's (and the extra shown while running), nothing else.
  for (const id of DRAWING_IDS) {
    for (const acc of ["now", "wait"] as const) {
      const out = drawing(id, acc, 1);
      const inn = drawing(id, acc, 0);
      assert.equal(out.length, inn.length, id);
      out.forEach((s, i) => {
        if (s.d !== inn[i].d) assert.ok(s.accent || s.lit || s.part === "extra" || s.part === "detail", `${id} ${acc} shape ${i}`);
      });
      assert.ok(out.some((s, i) => s.accent && s.d !== inn[i].d), `${id} ${acc}: the part is out of place while lit`);
    }
  }
});

test("eo_drawing_extras_while_running", () => {
  assert.equal(drawing("argus", "now").filter((s) => s.part === "extra").length, 1);
  assert.equal(drawing("argus", "wait").filter((s) => s.part === "extra").length, 0);
  assert.equal(drawing("rdLab", "now").filter((s) => s.part === "extra" && s.dash).length, 1);
  // Transition Intel: the 4th fin while running, the 8th while waiting.
  const fin = (acc: "now" | "wait") => drawing("transitionIntel", acc).filter((s) => s.part === "top").findIndex((s) => s.accent);
  assert.equal(fin("now"), 3);
  assert.equal(fin("wait"), 7);
});

test("eo_ac42_44_rail_motion_css", () => {
  const rule = (sel: string) => {
    const i = css.indexOf(`${sel} {`);
    assert.ok(i >= 0, sel);
    return css.slice(i, css.indexOf("}", i));
  };
  assert.match(rule('.hub-rail [data-seg="now"]::before'), /animation:[^;]*infinite/);
  assert.match(rule('.hub-rail [data-seg="wait"]'), /animation:[^;]*infinite/);
  for (const s of ["done", "idle", "unknown", "failed"]) assert.doesNotMatch(rule(`.hub-rail [data-seg="${s}"]`), /animation/, s);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\) \{\n {2}\.hub-rail \[data-seg\], \.hub-rail \[data-seg\]::before, \.hub-rail \[data-seg\]::after \{ animation: none; \}/);
  assert.match(rule('.hub-rail [data-seg="now"]'), /var\(--run\)/);
  assert.doesNotMatch(rule('.hub-rail [data-seg="now"]'), /var\(--hi/);
});
