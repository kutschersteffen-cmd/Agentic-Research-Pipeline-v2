import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// Figures and dates look the same on every page: nothing on screen follows the browser's language.
test("no figure or date is written in the browser's language", () => {
  const src = new URL("../src/", import.meta.url);
  const files = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f));
  const followsBrowser = /toLocale(Date|Time)?String\(\s*(\)|undefined|\[\])|Intl\.(Number|DateTime)Format\(\s*(\)|undefined|\[\])/;
  assert.ok(files.length > 100);
  assert.deepEqual(files.filter((f) => followsBrowser.test(readFileSync(new URL(f, src), "utf8"))), []);
});
