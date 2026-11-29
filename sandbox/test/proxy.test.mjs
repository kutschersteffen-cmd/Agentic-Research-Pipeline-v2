// node --test: the Tool Proxy split (spec hardened-execution-sandbox, Slice 1): per-run tool sockets, the unlisted
// operation breach (AC-7), backend names (AC-26), and a warm workerd child that does not outlive the proxy (AC-53).
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, readdirSync, statSync } from "node:fs";
import { createServer, request } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const SANDBOX = fileURLToPath(new URL("..", import.meta.url));
const sockDir = join(mkdtempSync(join(tmpdir(), "arp-proxy-test-")), "sock");
let api;
const seen = [];
let execute;

before(async () => {
  api = createServer((req, res) => {
    let body = "";
    req.on("data", (d) => { body += d; });
    req.on("end", () => {
      seen.push({ url: req.url, auth: req.headers.authorization });
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ ok: true }));
    });
  });
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  process.env.ARP_API_URL = `http://127.0.0.1:${api.address().port}`;
  process.env.ARP_SANDBOX_SOCK_DIR = sockDir;
  process.env.ARP_SANDBOX_WALL_MS = "10000";
  ({ execute } = await import("../server.mjs"));
});

after(() => api.close());

function postUnix(socketPath, path, body) {
  return new Promise((resolve, reject) => {
    const req = request({ socketPath, path, method: "POST", headers: { "content-type": "application/json" } }, (res) => {
      let text = "";
      res.on("data", (d) => { text += d; });
      res.on("end", () => resolve({ status: res.statusCode, body: JSON.parse(text) }));
    });
    req.on("error", reject);
    req.end(JSON.stringify(body));
  });
}

async function waitFor(fn, ms = 10000) {
  for (const t0 = Date.now(); Date.now() - t0 < ms;) {
    const value = fn();
    if (value) return value;
    await new Promise((r) => setTimeout(r, 50));
  }
  throw new Error("timed out");
}

test("AC-7: an unlisted operation on a run's tool socket is refused with 403 and fails the run", async () => {
  seen.length = 0;
  const running = execute({ code: "await new Promise((r) => setTimeout(r, 1500)); return 1", token: "tok",
    capabilities: ["resolve_entities"] });
  const sock = await waitFor(() => readdirSync(sockDir).find((n) => n.startsWith("tool-")));
  assert.match(sock, /^tool-[0-9a-f]{32}$/);
  assert.equal(statSync(sockDir).mode & 0o777, 0o700);
  const refused = await postUnix(join(sockDir, sock), "/tool/universe_build", {});
  assert.deepEqual(refused, { status: 403, body: { error: "unlisted_operation:universe_build" } });
  assert.deepEqual(await running, { status: "failed", result: null, error: "universe_build is not available in the sandbox",
    breach: "unlisted_operation:universe_build" });
  assert.equal(seen.length, 0); // nothing reached ARP's tool route, so no sandbox_execution_calls row
  assert.deepEqual(readdirSync(sockDir), []); // the run's socket is deleted when it ends
});

test("a listed operation goes from the isolate over the socket to ARP with the token the isolate never sees", async () => {
  seen.length = 0;
  const out = await execute({ code: "return await codemode.resolve_entities({names: ['x']})", token: "tok",
    capabilities: ["resolve_entities"] });
  assert.deepEqual(out, { status: "done", result: { ok: true }, error: null });
  assert.deepEqual(seen, [{ url: "/api/sandbox/tools/resolve_entities", auth: "Bearer tok" }]);
});

test("tier python is refused in this slice; an unknown tier is named", async () => {
  assert.equal((await execute({ code: "RESULT = 1", tier: "python" })).error, "tier python is not built yet");
  assert.equal((await execute({ code: "1", tier: "ruby" })).error, 'tier must be "js" or "python"');
});

function startProxy(env) {
  const child = spawn(process.execPath, ["server.mjs"], {
    cwd: SANDBOX, env: { PATH: process.env.PATH, ARP_SANDBOX_PORT: "0", ...env }, stdio: ["ignore", "pipe", "pipe"],
  });
  let out = "", err = "";
  child.stdout.on("data", (d) => { out += d; });
  child.stderr.on("data", (d) => { err += d; });
  const exited = new Promise((resolve) => child.on("exit", (code) => resolve({ code, out, err })));
  return { child, exited, output: () => ({ out, err }) };
}

test("AC-26: the reserved and unbuilt backend names make the proxy exit non-zero with their message", async () => {
  const cf = await startProxy({ ARP_SANDBOX_BACKEND: "cloudflare-sandbox" }).exited;
  assert.notEqual(cf.code, 0);
  assert.match(cf.err, /sandbox backend cloudflare-sandbox is reserved; no decision to send data to a third party/);
  const gke = await startProxy({ ARP_SANDBOX_BACKEND: "gke-gvisor" }).exited;
  assert.notEqual(gke.code, 0);
  assert.match(gke.err, /sandbox backend gke-gvisor is not built yet; use deno/);
  const crj = await startProxy({ ARP_SANDBOX_BACKEND: "cloud-run-jobs" }).exited;
  assert.match(crj.err, /sandbox backend cloud-run-jobs is not built yet; use deno/);
});

function childrenOf(pid) {
  try {
    return execFileSync("ps", ["-o", "pid=,comm=", "--ppid", String(pid)], { encoding: "utf8" }).trim().split("\n")
      .filter(Boolean).map((l) => l.trim().split(/\s+/));
  } catch {
    return [];
  }
}

test("AC-53: the proxy keeps one warm workerd child with an empty environment, and SIGTERM stops it", async () => {
  const dir = join(mkdtempSync(join(tmpdir(), "arp-proxy-test-")), "sock");
  const proxy = startProxy({ ARP_SANDBOX_BACKEND: "deno", ARP_SANDBOX_SOCK_DIR: dir, ARP_SANDBOX_SHARED_SECRET: "s" });
  const [pid] = await waitFor(() => childrenOf(proxy.child.pid).find(([, comm]) => comm.startsWith("workerd")));
  assert.match(proxy.output().out, /^sandbox listening on 127\.0\.0\.1:0/);
  const argv = JSON.parse(await waitFor(() => proxy.output().err.match(/spawn tier=js argv=(.*)/)?.[1]));
  assert.ok(argv.includes(`arp=unix:${dir}/${readdirSync(dir)[0]}`));
  assert.equal(execFileSync("cat", [`/proc/${pid}/environ`], { encoding: "utf8" }), ""); // no secret, no token
  proxy.child.kill("SIGTERM");
  assert.equal((await proxy.exited).code, 0);
  await waitFor(() => { try { process.kill(Number(pid), 0); return false; } catch { return true; } });
  assert.throws(() => statSync(dir)); // the socket directory is removed on exit
});

test("overlapping executions with a warm worker leave exactly the warm one, and stop() leaves none", async () => {
  const backend = await import("../backends/deno.mjs");
  await backend.start();
  const workerds = () => childrenOf(process.pid).filter(([, comm]) => comm.startsWith("workerd"));
  const outs = await Promise.all([1, 2, 3].map((n) => execute({ code: `return ${n}`, token: "t", capabilities: [] })));
  assert.deepEqual(outs.map((o) => o.result), [1, 2, 3]);
  await waitFor(() => workerds().length === 1);
  backend.stop();
  await waitFor(() => workerds().length === 0);
});

test("AC-53: SIGTERM during running executions leaves no workerd behind", async () => {
  const dir = join(mkdtempSync(join(tmpdir(), "arp-proxy-test-")), "sock");
  const port = 8792;
  const proxy = startProxy({ ARP_SANDBOX_PORT: String(port), ARP_SANDBOX_SOCK_DIR: dir, ARP_SANDBOX_WALL_MS: "60000" });
  await waitFor(() => proxy.output().out.includes("listening"));
  const runs = [1, 2, 3].map(() => fetch(`http://127.0.0.1:${port}/execute`, {
    method: "POST", body: JSON.stringify({ code: "while (true) {}", token: "t", capabilities: [] }),
  }).catch(() => null));
  const pids = (await waitFor(() => {
    const found = childrenOf(proxy.child.pid).filter(([, comm]) => comm.startsWith("workerd"));
    return found.length >= 4 ? found : null; // 3 busy runs plus the warm one
  })).map(([pid]) => Number(pid));
  proxy.child.kill("SIGTERM");
  assert.equal((await proxy.exited).code, 0);
  await Promise.all(runs);
  await waitFor(() => pids.every((pid) => { try { process.kill(pid, 0); return false; } catch { return true; } }));
});
