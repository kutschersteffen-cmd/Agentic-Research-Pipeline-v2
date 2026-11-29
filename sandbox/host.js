// Host worker: runs one exploration's code in a fresh workerd isolate (spec agent-panel-code-mode, Phase 4).
// The isolate sees one object, `codemode`; each method call comes back here over RPC. A capability outside the
// execution's list is refused without calling out; the rest go over this run's Unix socket (the ARP binding) to the
// proxy, server.mjs, which adds the execution token. Neither this worker nor the isolate ever holds the token.
import { DynamicWorkerExecutor, normalizeCode } from "@cloudflare/codemode";
import { RpcTarget } from "cloudflare:workers";

const RESULT_LIMIT = 262144;
const TURN_RESULT_LIMIT = 2097152; // a multi-turn turn's output (hardened-execution-sandbox Phase 1.1), asked per job

class Capabilities extends RpcTarget {
  constructor(job, env) {
    super();
    this.job = job;
    this.env = env;
    this.breach = null; // the first limit or lane breach: it fails the execution even if the code catches it
  }

  async callTool(name, args) {
    if (!this.job.capabilities.includes(name)) {
      const message = `${name} is not available in the sandbox`;
      this.breach ??= message;
      return { __codemode_control__: "error", message };
    }
    const res = await this.env.ARP.fetch(`http://proxy/tool/${encodeURIComponent(name)}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(args ?? {}),
    });
    const body = await res.json().catch(() => null);
    if (res.ok) return body;
    const detail = typeof body?.detail === "string" ? body.detail : body?.error;
    const message = typeof detail === "string" ? detail : `${name} failed with HTTP ${res.status}`;
    if (res.status === 429) this.breach ??= message;
    return { __codemode_control__: "error", message };
  }
}

// The executor reports a throw as `err.message`, which is undefined for a thrown string, object or empty Error, and
// would then read as a result. Rethrow every throw as an Error with a non-empty message; server.mjs also reports
// `done` only with a result.
function wrapThrows(code) {
  return `async () => {
  try {
    return await (${normalizeCode(code)})();
  } catch (e) {
    let message;
    try {
      if (e instanceof Error) message = String(e.message || e.name || "Error");
      else message = "code threw " + (typeof e === "string" ? e : (JSON.stringify(e) ?? String(e)));
    } catch {
      message = "code threw a value"; // its message, JSON or string form threw too
    }
    throw new Error(message);
  }
}`;
}

export default {
  async fetch(request, env) {
    const job = await request.json();
    // No nodejs_compat in the isolate: no `process`, no Node modules. Its outbound fetch and connect go to DENY.
    const loader = { load: (config) => env.LOADER.load({ ...config, compatibilityFlags: [] }) };
    const executor = new DynamicWorkerExecutor({ loader, globalOutbound: env.DENY, timeout: job.timeout_ms });
    const caps = new Capabilities(job, env);
    let out;
    try {
      out = await executor.execute(wrapThrows(job.code), [], { connectors: [{ name: "codemode", binding: caps }] });
    } catch (err) {
      out = { error: err instanceof Error ? err.message : String(err) };
    }
    if (caps.breach) return Response.json({ error: caps.breach });
    if (out.error !== undefined) return Response.json({ error: out.error });
    let json;
    try {
      json = JSON.stringify(out.result ?? null);
      if (json === undefined) throw new Error(`a ${typeof out.result} has no JSON form`);
    } catch (err) {
      return Response.json({ error: `result is not JSON: ${err.message}` });
    }
    const turn = job.max_result_bytes === TURN_RESULT_LIMIT;
    if (new TextEncoder().encode(json).length > (turn ? TURN_RESULT_LIMIT : RESULT_LIMIT)) {
      return Response.json({ error: turn ? "output exceeds 2 MB" : "result exceeds 256 KB" });
    }
    return Response.json({ result_json: json });
  },
};
