# Sandbox deployment

How the exploration sandbox (`sandbox/`) is built and run. Spec: `docs/superpowers/specs/2026-11-28-hardened-execution-sandbox.md`.
No step needs a Docker daemon, Docker Compose or `/var/run/docker.sock`.

## Pieces

- **The proxy**, `sandbox/server.mjs` (Node 22, trusted). Listens on `127.0.0.1:8790` (`ARP_SANDBOX_PORT`,
  `ARP_SANDBOX_HOST`), answers `POST /check`, `POST /execute` and `GET /health`, and needs `X-Sandbox-Secret` equal to
  `ARP_SANDBOX_SHARED_SECRET` on the first two. It holds each run's execution token, checks every tool call against the
  run's operation list and relays allowed calls to `ARP_API_URL` (default `http://127.0.0.1:8000`) at
  `/api/sandbox/tools/<op_id>` with the token.
- **The backend**, `sandbox/backends/<ARP_SANDBOX_BACKEND>.mjs`, which runs the workers. Its interface is `start()`,
  `dispatch(tier, request)`, `runtime()`, `stop()`. Only `deno` (the default) is built.
- **Tier A (`tier="js"`)**: one `workerd` process per run (`sandbox/sandbox.capnp`, `globalOutbound = "deny"`), started
  with an empty environment. Its only reachable address is that run's tool socket,
  `$ARP_SANDBOX_SOCK_DIR/tool-<128-bit hex>` (default directory `$TMPDIR/arp-sock-<proxy pid>`, mode 0700, removed
  when the proxy exits; each socket is deleted when its run ends). The proxy keeps one such process started ahead of
  the next run, so a run does not wait for `workerd` to boot; each process still serves exactly one run.
- **Tier B (`tier="python"`)**: Python in Pyodide inside one Deno process per run (`sandbox/py/runner.ts`, Python part
  `sandbox/py/harness.py`, Node side `sandbox/py/tier_b.mjs`), started as
  `deno run --no-prompt --cached-only --allow-read=<repo>/sandbox/py/pyodide --v8-flags=--max-old-space-size=256
  sandbox/py/runner.ts` in an empty temporary directory. Its environment holds only `PATH=/usr/bin:/bin` (no secret;
  without it Deno cannot resolve a command name and fails before its permission check). No network, env, write, run,
  FFI or sys permission, and `Deno.dlopen` is removed before user code runs. The proxy sends `harness.py`, the
  generated `am_sdk.py` (the `/execute` body's `sdk`) and the code as one JSON line on stdin; each
  `_bridge.invoke_op(op, args)` / `am_sdk.<op>(...)` call comes back as a JSON line on stdout, goes through the same
  relay as Tier A and is answered on stdin. The code assigns its answer to `RESULT` (DataFrame to records, numpy to
  Python, dates to ISO strings, NaN/Inf to `null` with the warning `non_finite_values_coerced_to_null`), at most 2 MB
  (`output exceeds 2 MB`) and, for a single run, 256 KB (`result exceeds 256 KB`); stdout is kept up to 32 KB.
  A pre-check refuses more than 500 lines, code that does not parse, and imports of `ctypes`, `cffi`, `subprocess`,
  `socket`, `ssl`, `http`, `urllib`, `requests`, `httpx`, `multiprocessing`, `js`, `pyodide.ffi` and calls of
  `os.system`/`os.popen` (`import of '<module>' is not allowed`); it is hygiene, the permission set is the boundary.
  The proxy keeps one warm process with Pyodide and the 5 packages loaded (about 650-700 MB RSS); a run takes it and a
  new one starts. `/check` with `tier="python"` runs the pre-check in a long-lived process that runs no code.

The proxy logs each worker start to stderr as `spawn tier=<tier> argv=<json>`. On `SIGTERM` or `SIGINT` it stops its
workers and exits 0.

## Backend names

| `ARP_SANDBOX_BACKEND` | Result |
|---|---|
| `deno` (default) | Built: Tier A `workerd`, Tier B Deno + Pyodide, as child processes of the proxy. |
| `gke-gvisor` | Exits 1: `sandbox backend gke-gvisor is not built yet; use deno`. Planned: GKE Sandbox (`runtimeClassName: gvisor`) for native or heavy packages. |
| `cloud-run-jobs` | Exits 1: `sandbox backend cloud-run-jobs is not built yet; use deno`. Planned: one Cloud Run job per run, Tier B only. |
| `cloudflare-sandbox` | Exits 1: `sandbox backend cloudflare-sandbox is reserved; no decision to send data to a third party`. |

The optional production backends get their own spec.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `ARP_SANDBOX_WALL_MS` | 30000 | Tier A wall time, then `SIGKILL` and `execution exceeded <n> s`. |
| `ARP_SANDBOX_MEMORY_MB` | 512 | Tier A RSS limit, read from `/proc/<pid>/status`, then `SIGKILL`. |
| `ARP_SANDBOX_MAX_PARALLEL` | 4 | Concurrent `/execute` requests; more get HTTP 429. |
| `ARP_SANDBOX_WORKERD` | the `workerd` npm binary | Path to `workerd`. |
| `ARP_SANDBOX_SOCK_DIR` | `$TMPDIR/arp-sock-<pid>` | Directory for the per-run tool sockets. |
| `ARP_SANDBOX_PY_WALL_MS` | 60000 | Tier B wall time, then `SIGKILL` and `execution exceeded <n> s`. |
| `ARP_SANDBOX_PY_MEMORY_MB` | 1024 | Tier B RSS limit, read every 100 ms (`/proc/<pid>/status`, else `ps -o rss=`), then `SIGKILL` and `execution exceeded the <n> MB memory limit`; a `MemoryError` reads the same. |
| `ARP_SANDBOX_DENO` | `deno` on `PATH` | Path to `deno`. |
| `ARP_SANDBOX_SHARED_SECRET` | none | Required by the API with `ARP_AUTH_MODE=local`; the API sends it as `X-Sandbox-Secret`. |

## Running it locally

`bash backend/scripts/e2e_stack.sh up` needs `deno` 2.x on `PATH` (else it exits 1 with
`deno 2.x is required for the sandbox (ARP_SANDBOX_BACKEND=deno)`), runs `deno task fetch-pyodide`, then starts the proxy with a fresh random secret (written to
`$TMPDIR/arp-e2e/sandbox_secret`, reused by `restart-api`), and `down` stops it and its workers. By hand:

```
cd sandbox && npm ci && npm run build
(cd py && deno task fetch-pyodide)   # once; needs network, about 400 MB download, 45 MB kept
ARP_SANDBOX_SHARED_SECRET=... node server.mjs
```

Without `deno` on `PATH`, or without the vendored Pyodide, the proxy still starts and serves Tier A; it logs
`tier python off: ...` and answers Python runs with that message.

## Building the image with BuildKit

`sandbox/Dockerfile` (Node 22, `workerd`, Deno from `denoland/deno:bin-<pin>`, and Pyodide vendored at build time)
builds with BuildKit alone:

```
docker buildx build -t arp-sandbox sandbox/          # buildx with a remote or container-less builder
buildctl build --frontend dockerfile.v0 --local context=sandbox --local dockerfile=sandbox \
  --output type=image,name=arp-sandbox                # plain buildkitd
```

Running the image needs a container runtime only where it is deployed (for example GKE or Cloud Run); dev and CI run
the proxy directly as above. `docker-compose.yml` keeps its `sandbox` service for hosts that do have Docker.

## Pins

`sandbox/py/versions.json` pins Deno `2.5.6` and Pyodide `0.29.3` (its lock has `statsmodels`). At startup the proxy
compares `deno --version` and the vendored `sandbox/py/pyodide/package.json` with them and exits 1 before `/health`
answers on a mismatch: `deno <found> does not match the pinned <pin> (sandbox/py/versions.json)`, or the same for
`pyodide`. The Pyodide version is read from `package.json` because `pyodide-lock.json`'s `info.version` reads
`0.28.0.dev0` in the 0.29.3 release. `deno task fetch-pyodide` (`sandbox/py/fetch_pyodide.ts`) downloads the pinned
release from GitHub and keeps only the core files and the wheels of `numpy`, `pandas`, `scipy`, `statsmodels`,
`pydantic` and their dependencies, and marks the vendored `package.json` `"type": "commonjs"` so Deno can load
`pyodide.asm.js` from a local file. To move a pin, change `versions.json`, the `deno-version` of `denoland/setup-deno`
in `.github/workflows/ci.yml` and `holdout.yml`, and the `denoland/deno:bin-<pin>` stage in `sandbox/Dockerfile`.
