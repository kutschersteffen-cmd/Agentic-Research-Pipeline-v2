// What the `deno` and `node` execution backends share (spec hardened-execution-sandbox, D11 and D12): workers are plain
// child processes of the proxy. Tier A ("js") runs in a fresh workerd process per execution, whose only reachable
// address is that run's Unix tool socket. Tier B ("python") runs Pyodide in a fresh process per execution
// (sandbox/py/tier_b.mjs, with the backend's command line), whose tool calls come back over its stdin/stdout to the
// same relay.
// Interface shared by every backend: start(), dispatch(tier, request), runtime(), stop().
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

import { checkCode } from "../check.mjs";
import { openRun, toolSocket } from "../relay.mjs";

const here = dirname(dirname(fileURLToPath(import.meta.url))); // sandbox/
const WORKERD = process.env.ARP_SANDBOX_WORKERD || createRequire(import.meta.url)("workerd").default; // the native binary
const WALL_MS = Number(process.env.ARP_SANDBOX_WALL_MS ?? 30000);
const API_URL = new URL(process.env.ARP_API_URL ?? "http://127.0.0.1:8000");
const MEMORY_MB = Number(process.env.ARP_SANDBOX_MEMORY_MB ?? 512);
const RESULT_LIMIT = 262144; // as host.js

let warm = null; // promise of one pre-started Tier A worker, so a run does not wait for workerd; only after start()
let started = false;
let stopping = false;
const live = new Set(); // every workerd process not yet stopped: stop() kills all of them, running runs included

export function rssMb(pid) {  // Linux: resident set size from the VmRSS line (kB) of /proc; null where it cannot be read
  try {
    const kb = readFileSync(`/proc/${pid}/status`, "utf8").match(/^VmRSS:\s*(\d+) kB/m);
    return kb ? Number(kb[1]) / 1024 : null;
  } catch {
    return null;
  }
}

async function startWorkerd() {
  const sock = await toolSocket();
  if (stopping) {
    sock.close();
    throw new Error("sandbox is stopping");
  }
  const argv = ["serve", "sandbox.capnp", "--experimental", "--socket-addr", "http=127.0.0.1:0",
    "--external-addr", `arp=unix:${sock.path}`, "--control-fd=3"];
  console.error(`spawn tier=js argv=${JSON.stringify(argv)}`);
  // An empty environment: nothing the proxy was started with reaches workerd.
  const child = spawn(WORKERD, argv, { cwd: here, env: {}, stdio: ["ignore", "ignore", "pipe", "pipe"] });
  let stderr = "";
  child.stderr.on("data", (d) => { stderr = (stderr + d).slice(-2000); });
  const port = new Promise((resolve, reject) => {
    let buf = "";
    child.stdio[3].on("data", (d) => {
      buf += d;
      const line = buf.split("\n").find((l) => l.includes('"listen"'));
      if (line) resolve(JSON.parse(line).port);
    });
    child.on("error", reject); // a missing or non-executable binary fails this execution, not the service
    child.on("exit", (code) => reject(new Error(`workerd exited (${code}): ${stderr.trim()}`)));
  });
  port.catch(() => {}); // a warm worker that dies is replaced; its run, if any, sees the rejection itself
  const worker = { child, port, sock, stop() { if (!live.delete(worker)) return; child.kill("SIGKILL"); sock.close(); } };
  live.add(worker);
  child.on("exit", () => worker.stop());
  return worker;
}

function refill() {
  warm = started ? startWorkerd() : null;
  warm?.catch(() => {}); // a refill that fails is retried by the next take
}

// Synchronous up to the returned promise, so overlapping dispatches never share or drop a worker.
function takeWorker() {
  const next = warm ?? startWorkerd();
  refill();
  return next.catch(() => null).then((w) => (w && live.has(w) ? w : startWorkerd()));
}

async function runJs({ code, token, capabilities, max_result_bytes }) {
  const checked = checkCode(code);
  if (!checked.ok) return { status: "failed", result: null, error: checked.error };
  const run = openRun({ token, capabilities }, API_URL);
  const worker = await takeWorker();
  worker.sock.attach(run);
  const { child, port } = worker;
  let timer, watch;
  const wall = new Promise((resolve) => {
    timer = setTimeout(() => resolve({ status: "timeout", result: null, error: `execution exceeded ${WALL_MS / 1000} s` }), WALL_MS);
  });
  // workerd has no per-isolate memory cap outside Cloudflare, so the whole process is watched and killed at the limit.
  const memory = new Promise((resolve) => {
    watch = setInterval(() => {
      if ((rssMb(child.pid) ?? 0) > MEMORY_MB) {
        child.kill("SIGKILL");
        resolve({ status: "failed", result: null, error: `execution exceeded the ${MEMORY_MB} MB memory limit` });
      }
    }, 20);
  });
  const exec = (async () => {
    const res = await fetch(`http://127.0.0.1:${await port}/`, {
      method: "POST",
      body: JSON.stringify({ code, capabilities: Array.isArray(capabilities) ? capabilities : [], timeout_ms: WALL_MS + 5000,
        max_result_bytes }),
    });
    const out = await res.json();
    if (out.error !== undefined) return { status: "failed", result: null, error: String(out.error) };
    if (typeof out.result_json !== "string") return { status: "failed", result: null, error: "code failed without a message" };
    return { status: "done", result: JSON.parse(out.result_json), error: null };
  })().catch((err) => ({ status: "failed", result: null, error: `sandbox error: ${err.message}` }));
  let out;
  try {
    out = await Promise.race([memory, exec, wall]);
  } finally {
    clearTimeout(timer);
    clearInterval(watch);
    worker.stop();
  }
  // A refused operation fails the run even if its code caught the refusal (a timeout still reads as a timeout).
  if (run.breach && out.status !== "timeout") return { status: "failed", result: null, error: run.breach.error, breach: run.breach.breach };
  return out;
}

// One backend: Tier A as above, Tier B from `tierB` (null when `pythonProblem` turned it off). `pythonOff()` resolves to
// an error message while Tier B must not run (node: its network self-test failed), else null; `startPython(options)`
// starts Tier B (node: its self-test first) and `stopPython()` ends it.
export function createLocalBackend({ name, pythonProblem, tierB, pythonOff = async () => null,
  startPython = () => tierB?.start(), stopPython = () => tierB?.stop() }) {
  async function runPython({ code, sdk, token, capabilities, max_result_bytes }) {
    if (!tierB) return { status: "failed", result: null, error: pythonProblem.message };
    const off = await pythonOff();
    if (off) return { status: "failed", result: null, error: off, warnings: [] };
    const checked = await tierB.check(code); // refused code does not use up the warm worker
    if (!checked.ok) return { status: "failed", result: null, error: checked.error, warnings: [] };
    const run = openRun({ token, capabilities }, API_URL);
    const out = await tierB.execute({ code, sdk, run });
    if (run.breach && out.status !== "timeout") {
      return { status: "failed", result: null, error: run.breach.error, breach: run.breach.breach, warnings: [] };
    }
    // A single run keeps Tier A's 256 KB result cap; a multi-turn turn asks for 2 MB (max_result_bytes), which the
    // harness already enforces ("output exceeds 2 MB").
    const turn = max_result_bytes === 2097152;
    if (!turn && out.status === "done" && Buffer.byteLength(JSON.stringify(out.result ?? null)) > RESULT_LIMIT) {
      return { status: "failed", result: null, error: "result exceeds 256 KB", warnings: [] };
    }
    return out;
  }

  // The Python pre-check (500 lines, parse, blocked imports); `ok` when Tier B is off, since execute then says why;
  // while pythonOff() names a reason, `ok=false` with it.
  async function checkPython(code) {
    if (!tierB) return { ok: true, error: null };
    const off = await pythonOff();
    return off ? { ok: false, error: off } : tierB.check(code);
  }

  async function pythonWarmReady() {  // tests: the warm Tier B process has loaded Pyodide and the packages
    return tierB ? tierB.warmReady() : false;
  }

  async function start(options = {}) {
    started = true;
    stopping = false;
    startPython(options);
    if (!warm) refill();
    await warm.catch((err) => console.error(`warm worker did not start: ${err.message}`));
  }

  async function dispatch(tier, request) {
    if (tier === "js") return runJs(request);
    if (tier === "python") return runPython(request);
    return { status: "failed", result: null, error: 'tier must be "js" or "python"' };
  }

  function runtime() {
    return { backend: name, tiers: tierB ? ["js", "python"] : ["js"], warm_python_pid: tierB?.warmPid() ?? null };
  }

  function stop() {
    started = false;
    stopping = true;
    stopPython();
    warm = null;
    for (const worker of [...live]) worker.stop();
  }

  return { pythonProblem, start, dispatch, runtime, stop, checkPython, pythonWarmReady };
}
