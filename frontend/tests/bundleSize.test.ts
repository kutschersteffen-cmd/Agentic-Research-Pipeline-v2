import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

/** Runs the check on a build whose main script has `kb` KB that do not compress. */
function check(kb: number) {
  const dist = mkdtempSync(join(tmpdir(), "bundle-"));
  mkdirSync(join(dist, "assets"));
  writeFileSync(join(dist, "assets", "main-x.js"), randomBytes(kb * 1024));
  writeFileSync(join(dist, "index.html"), '<script type="module" crossorigin src="./assets/main-x.js"></script>');
  return spawnSync(process.execPath, ["scripts/bundle-size.mjs", dist], { encoding: "utf8" });
}

test("the build fails once the main script is more than 170 KB above its size on main (spec shadcn-look, AC-26)", () => {
  assert.equal(check(380).status, 0);
  const over = check(385);
  assert.equal(over.status, 1);
  assert.match(over.stderr, /too large/);
});
