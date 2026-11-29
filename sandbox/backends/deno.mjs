// The `deno` execution backend (spec hardened-execution-sandbox, D11): Tier A in workerd, Tier B as Pyodide in a Deno
// process with no permission but reading the vendored Pyodide (backends/local.mjs, py/tier_b.mjs).
// Interface shared by every backend: start(), dispatch(tier, request), runtime(), stop().
import { createTierB, runtimeProblem } from "../py/tier_b.mjs";
import { createLocalBackend } from "./local.mjs";

export { rssMb } from "./local.mjs";

// Tier B: a version that differs from sandbox/py/versions.json stops the proxy (server.mjs); a missing deno or Pyodide
// only turns Tier B off, so Tier A still serves where Deno is not installed.
export const pythonProblem = runtimeProblem();

export const { start, dispatch, runtime, stop, checkPython, pythonWarmReady } =
  createLocalBackend({ name: "deno", pythonProblem, tierB: pythonProblem ? null : createTierB() });
