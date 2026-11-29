// node --test: a multi-turn turn asks for the 2 MB output cap (spec hardened-execution-sandbox, Phase 1.1).
import assert from "node:assert/strict";
import { before, test } from "node:test";

let execute;

before(async () => {
  process.env.ARP_SANDBOX_WALL_MS = "5000";
  ({ execute } = await import("../server.mjs"));
});

const run = (code, extra = {}) => execute({ code, token: "tok", capabilities: [], ...extra });

test("with max_result_bytes = 2 MB a 300 KB result passes and a 3 MB one fails", async () => {
  const ok = await run('return "a".repeat(300000)', { max_result_bytes: 2097152 });
  assert.equal(ok.status, "done");
  assert.equal(ok.result.length, 300000);
  const big = await run('return "a".repeat(3000000)', { max_result_bytes: 2097152 });
  assert.deepEqual(big, { status: "failed", result: null, error: "output exceeds 2 MB" });
});

test("any other max_result_bytes keeps the 256 KB cap", async () => {
  const out = await run('return "a".repeat(300000)', { max_result_bytes: 99999999 });
  assert.deepEqual(out, { status: "failed", result: null, error: "result exceeds 256 KB" });
});
