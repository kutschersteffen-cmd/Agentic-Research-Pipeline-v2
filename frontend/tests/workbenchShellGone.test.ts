import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

// Spec workbench-shell, AC-14: the pieces the one shell replaced are gone. The names are built from parts so this file does not name them.
const GONE = [["ag", "resizer"].join("-"), ["ArgusMeridian", "RightPane"].join(""), ["ThemeLab", "RightPane"].join(""), ["ThemeLab", "Research"].join("")];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? (f === "node_modules" ? [] : files(p)) : /\.(tsx?|css)$/.test(f) ? [p] : [];
  });
}

test("no file of frontend/src or frontend/tests names a removed shell piece", () => {
  const root = new URL("..", import.meta.url).pathname;
  const hits = ["src", "tests"].flatMap((d) => files(join(root, d))).flatMap((f) => {
    const text = readFileSync(f, "utf8");
    return GONE.filter((g) => text.includes(g)).map((g) => `${f}: ${g}`);
  });
  assert.deepEqual(hits, []);
});
