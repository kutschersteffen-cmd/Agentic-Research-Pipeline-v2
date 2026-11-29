// The proxy's side of a run's tool calls (spec hardened-execution-sandbox, Phase 1.1). A run holds the execution
// token; workers never see it. Tier A reaches its run over a per-run Unix socket (toolSocket), Tier B over its pipes.
import { randomBytes } from "node:crypto";
import { chmodSync, mkdirSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BODY_LIMIT = 1 << 20;
let sockDir = null;

// ARP_SANDBOX_SOCK_DIR (default $TMPDIR/arp-sock-<proxy pid>), mode 0700, removed when the proxy exits.
export function socketDir() {
  if (sockDir) return sockDir;
  sockDir = process.env.ARP_SANDBOX_SOCK_DIR || join(tmpdir(), `arp-sock-${process.pid}`);
  mkdirSync(sockDir, { recursive: true, mode: 0o700 });
  chmodSync(sockDir, 0o700);
  const dir = sockDir;
  process.on("exit", () => rmSync(dir, { recursive: true, force: true }));
  return sockDir;
}

// One execution's tool access: ops outside `capabilities` are refused here (and recorded as the run's breach) without
// reaching ARP; the rest are relayed to ARP's tool route with the token.
export function openRun({ token, capabilities }, apiUrl) {
  const allowed = new Set(Array.isArray(capabilities) ? capabilities : []);
  const run = {
    breach: null,
    async call(op, args) {
      if (!allowed.has(op)) {
        const breach = `unlisted_operation:${op}`;
        run.breach ??= { breach, error: `${op} is not available in the sandbox` };
        return { status: 403, body: { error: breach } };
      }
      try {
        const res = await fetch(new URL(`/api/sandbox/tools/${encodeURIComponent(op)}`, apiUrl), {
          method: "POST",
          headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
          body: JSON.stringify(args ?? {}),
        });
        return { status: res.status, body: await res.json().catch(() => null) };
      } catch (err) {
        return { status: 502, body: { detail: `ARP did not answer: ${err.message}` } };
      }
    },
  };
  return run;
}

async function readJson(req) {
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > BODY_LIMIT) throw new Error("body too large");
    chunks.push(chunk);
  }
  return chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf8")) : {};
}

// A Unix socket with a 128-bit random name, answering `POST /tool/<op_id>` for the run attached to it. It can be
// opened before its run (a warm worker); calls before attach() or after close() find no run and get 409.
export async function toolSocket() {
  const path = join(socketDir(), `tool-${randomBytes(16).toString("hex")}`);
  let run = null;
  const server = createServer(async (req, res) => {
    const reply = (status, body) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(JSON.stringify(body));
    };
    try {
      const op = req.method === "POST" && req.url.startsWith("/tool/") ? decodeURIComponent(req.url.slice(6)) : null;
      const args = await readJson(req);
      if (!op) return reply(404, { error: "not found" });
      if (!run) return reply(409, { error: "no run on this socket" });
      const out = await run.call(op, args);
      return reply(out.status, out.body);
    } catch (err) {
      return reply(400, { error: err.message });
    }
  });
  await new Promise((resolve, reject) => server.once("error", reject).listen(path, resolve));
  return {
    path,
    attach(r) { run = r; },
    close() {
      run = null;
      server.close();
      server.closeAllConnections?.();
      rmSync(path, { force: true });
    },
  };
}
