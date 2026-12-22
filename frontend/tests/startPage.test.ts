import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Start page simplified (docs/superpowers/specs/2026-11-15-start-page-simplified-design.md).
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
// Every top-level body of `sel { … }` (selector matched exactly at a line start).
const bodies = (src: string, sel: string) => {
  const out: string[] = [];
  const esc = sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  for (const m of src.matchAll(new RegExp(`(?:^|\\n|\\s)${esc} \\{([^}]*)\\}`, "g"))) out.push(m[1]);
  assert.ok(out.length, `${sel} rule missing`);
  return out.join(";");
};

test("sp_ac12c_status_word_colours", () => {
  const want: Record<string, string> = { wait: "var(--hi-ink)", now: "var(--run)", failed: "var(--low)", done: "var(--muted)", idle: "var(--muted)", unknown: "var(--muted)" };
  for (const [tone, c] of Object.entries(want)) assert.ok(bodies(css, `.hub-status-${tone}`).includes(`color: ${c}`), tone);
});
test("sp_ac12d_marks", () => {
  const m = bodies(css, ".hub-mark");
  assert.match(m, /width:\s*8px/); assert.match(m, /height:\s*8px/); assert.doesNotMatch(m, /border-radius:\s*(?!0)/);
  const fills: Record<string, string> = { done: "var(--text)", now: "var(--run)", wait: "var(--hi)", failed: "var(--low)" };
  for (const [s, c] of Object.entries(fills)) assert.ok(bodies(css, `.hub-mark-${s}`).includes(`background: ${c}`), s);
  assert.match(bodies(css, ".hub-mark-idle"), /box-shadow:\s*inset 0 0 0 1px var\(--muted\)/);
  assert.match(bodies(css, ".hub-mark-unknown"), /outline:\s*1px dashed var\(--muted\)/);
});
test("sp_ac12e_running_is_never_amber", () => {
  for (const m of css.matchAll(/(^|\n)([^{}\n]*-now[^{}\n]*)\{([^}]*)\}/g)) {
    const sel = m[2].trim();
    if (!/^(\.hub-status-now|\.hub-mark-now|\.hub-card)/.test(sel)) continue;
    assert.doesNotMatch(m[3], /var\(--hi|var\(--await/, sel);
  }
  assert.match(bodies(css, ".hub-mark-now"), /var\(--run\)/);
});
// UI polish 1, F7: the failed tile uses the failed colour, never amber.
test("pol_ac6c_no_hidden_hub_h1", () => {
  assert.doesNotMatch(css, /\.hub-nav\s*~\s*\.page\s*>\s*h1/);
});
