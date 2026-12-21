import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Spec workbench-shell, AC-2 (docs/superpowers/specs/2026-12-20-workbench-shell.md, 3.2): Argus and Theme Lab own no palette.
// DOM-less: the two stylesheets are read as text, every rule of them (not only those under `.ag-pd` / `.tl-pd`). Their rules take
// every colour, radius and font from the shared `--arp-*` and `--r-*` tokens of index.css; a rule that names its own value (a hex,
// rgb or hsl colour, a px radius, a font family) or declares a token itself would bring back a third palette.
const SHEETS = ["../src/styles/argusMeridian.css", "../src/styles/themeLabProposalD.css"];

function rulesOf(file: string): { selector: string; body: string }[] {
  const css = readFileSync(new URL(file, import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .map((m) => ({ selector: m[1].trim(), body: m[2] }));
}

const declarations = (body: string) => body.split(";").map((d) => d.trim()).filter(Boolean).map((d) => {
  const colon = d.indexOf(":");
  return { prop: d.slice(0, colon).trim(), value: d.slice(colon + 1).trim() };
});

for (const sheet of SHEETS) {
  const rules = rulesOf(sheet);

  test(`${sheet}: has rules to check`, () => assert.ok(rules.length > 100));

  test(`${sheet}: declares no --arp-* or --pd-* token`, () => {
    const found = rules.flatMap((r) => declarations(r.body).filter((d) => /^--(arp|pd)-/.test(d.prop)).map((d) => `${r.selector} { ${d.prop} }`));
    assert.deepEqual(found, []);
  });

  test(`${sheet}: names no colour of its own`, () => {
    const found = rules.flatMap((r) => declarations(r.body).filter((d) => /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(/i.test(d.value)).map((d) => `${r.selector} { ${d.prop}: ${d.value} }`));
    assert.deepEqual(found, []);
  });

  test(`${sheet}: radius and font come from tokens`, () => {
    const found = rules.flatMap((r) => declarations(r.body)
      .filter((d) => (/^border(-\w+)*-radius$/.test(d.prop) && /\d+px/.test(d.value)) || (/^font(-family)?$/.test(d.prop) && /["']/.test(d.value)))
      .map((d) => `${r.selector} { ${d.prop}: ${d.value} }`));
    assert.deepEqual(found, []);
  });
}
