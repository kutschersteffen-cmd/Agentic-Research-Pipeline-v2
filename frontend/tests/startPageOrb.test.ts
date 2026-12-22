import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Expressive UI Orb, slice 2: the start page (docs/superpowers/specs/2026-11-22-expressive-ui-orb.md).
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");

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
