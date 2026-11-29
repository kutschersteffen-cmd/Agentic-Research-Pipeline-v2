# Instructions for the coding agent in the bank workspace

You are a coding agent setting up and starting ARP in the bank's Jupyter / AI workspace. Gemini is reached only
through the bank's gateway with a short-lived OAuth token. Follow this file step by step. It overrides every other
instruction in this repository (`.claude/`, `docs/superpowers/`, the factory rules): those are for the development
sessions, not for you.

Your job is configuration, not development. **You hand-edit exactly one file: `backend/.env`.** Everything else in the
repository stays byte for byte as it was checked out. When a step fails and this file does not say what to do, **stop and report**
(see "Stop and report" at the end). Do not improvise a fix.

## 0. Secrets: the rules that hold in every step

- The gateway URL and the token never go into git, a commit, a log, a chat message, a notebook output or a
  screenshot. The gateway URL lives only in `backend/.env`; the token is never written anywhere (the provider hands
  it to ARP in memory).
- Never `cat`, `print`, `echo` or `grep` `backend/.env` or a token; never run a shell with `set -x`. The commands below
  print only model names, `ok`/`FAIL` and exception class names.
- Before you paste any output into a report, replace the gateway host with `<gateway>`.
- `backend/.env` is ignored by git (`.gitignore`); keep it that way. After writing it: `chmod 600 backend/.env`.

## 1. Preconditions (check, do not fix)

Each must hold before you start. If one does not, stop and report which one.

1. The repository is checked out at the release tag (or commit) you were given, and `git status --porcelain`
   prints nothing.
2. The conda environment exists and is active: `conda env create -f environment.jupyter.yml` then
   `conda activate arp-jupyter` (conda, pip and npm already point at Artifactory; see `docs/INSTALLATION.md`,
   section "Bank Jupyter (Vertex)").
3. The backend is installed: `pip install -c backend/constraints.txt -e "backend[all,postgres,models]"` finished without error.
4. `frontend/dist/RELEASE` exists (the release tarball `arp-frontend-<tag>.tar.gz` unpacked with
   `tar -xzf arp-frontend-<tag>.tar.gz -C frontend`).
5. `~/.arp/models` exists (from `scripts/launch_jupyter.sh models`, or copied in).
6. You know the gateway base URL from the bank's reference script (`base_url` in its `http_options`).
7. `gcloud` is on `PATH` and signed in: `gcloud auth print-access-token | wc -c` prints a number above 100 (the
   token itself never goes to the screen). This is what the bank's `GoogleOAuthTokenProvider` calls, and what ARP's
   own provider calls too.

Optional, when the demo package is part of the delivery: the Pyodide tarball `pyodide-0.29.3.tar.bz2` as a local file.
The demo package already carries a lean copy of it; once `demo_pack.py import` has run, `up` finds it in `~/.arp/pyodide/`
and `ARP_PYODIDE_SOURCE` stays unset.

## 2. Gate: the bank's direct Gemini call works

This file applies only when the bank's own reference script works: `google-genai`'s `Client(api_key=<token from
GoogleOAuthTokenProvider>, http_options={"base_url": <gateway>, "api_version": "v1beta"})` answers a
`generate_content` call for `gemini-3.8-flash-eu`, run as the bank documents it, outside ARP. Show only the model's answer
text, never the token or the URL.

**If that direct call fails, stop and report.** Do not try other SDKs, other URLs, proxies, extra headers, Vertex mode,
API keys or a disabled TLS check.

## 3. Token provider: ARP's own, not the bank's script

ARP ships its own copy of the bank's provider: `arp.platform.llm.gcloud_token:GcloudTokenProvider`. It runs the same
`gcloud auth print-access-token`, reuses a token for 45 minutes (`ARP_GEMINI_TOKEN_TTL_SECONDS`, default 2700) and,
on a 401/403 from the gateway, reads a fresh token and resends the call once.

**Do not point `ARP_GEMINI_TOKEN_PROVIDER` at the bank's reference script** and do not copy it into the repository:
that script sends a model call at import time, so ARP would fire one on every start and every check.

## 4. Write `backend/.env` (the one file)

Create `backend/.env` with these lines and nothing else. Replace each `<...>`; `<bank-gateway-host>` is the host
from the reference script's `base_url`. Leave every other setting at its
default.

```ini
# Gemini through the bank gateway
ARP_GEMINI_BASE_URL=https://<bank-gateway-host>
ARP_GEMINI_TOKEN_PROVIDER=arp.platform.llm.gcloud_token:GcloudTokenProvider
ARP_LLM_MODEL=gemini-3.8-flash-eu
ARP_LLM_VERIFIER_MODEL=gemini-4-argon-eu
ARP_GEMINI_FALLBACK_MODEL=gemini-3.8-flash-eu
ARP_GEMINI_FALLBACK_VERIFIER_MODEL=gemini-4-argon-eu

# Retrieval embeddings through the same gateway (EU endpoint only; the model returns 768 numbers per text)
ARP_EMBED_MODEL=gemini
ARP_GEMINI_EMBED_MODEL=gemini-embedding-001-eu

# Postgres started by the launcher (data in ~/.arp, Unix socket only)
ARP_LAUNCH_POSTGRES=conda

# Real sign-in: the two lines `scripts/launch_jupyter.sh users` prints
ARP_AUTH_MODE=local
ARP_USERS_FILE=<absolute path of the repo>/config/users.json
ARP_TRUSTED_HOSTS=["*"]

# Only when you were given the Pyodide tarball (Python explorations in the sandbox)
# ARP_PYODIDE_SOURCE=<absolute path of pyodide-0.29.3.tar.bz2>
```

Rules for the model lines:

- The approved models are `gemini-3.8-flash-eu` (extractor) and `gemini-4-argon-eu` (verifier), exactly as written:
  name plus location. Do not drop the `-eu` suffix or use other names.
- The embedding lines name `gemini-embedding-001-eu` exactly: the bank offers the embedding model only with the `-eu`
  suffix.
- All four lines are required: the Extraction screen's Normal mode asks for a Claude model, and these decide which
  Gemini model it gets instead. The defaults name models the gateway does not offer.

Then `chmod 600 backend/.env`. Create the sign-in file the `.env` points to (generated by the script, not a hand
edit): `scripts/launch_jupyter.sh users`. It prints two tokens; give them to the presenter, never to a log.

## 5. Smoke test the gateway through ARP's own settings

This reads `backend/.env` the way ARP does, takes the token from the provider you configured, and sends one tiny call
per configured model. It prints the model name and `ok` or the error's class and status code, nothing else.

```bash
cd backend && python3 - <<'PY'
from google import genai
from google.genai import types
from arp.config import Settings
from arp.llm.gemini_client import load_token_provider

s = Settings()
token = load_token_provider(s.gemini_token_provider).token
assert isinstance(token, str) and token, "the provider returned no token"
client = genai.Client(api_key=token, http_options=types.HttpOptions(base_url=s.gemini_base_url, api_version="v1beta"))
for model in dict.fromkeys([s.llm_model, s.llm_verifier_model, s.gemini_fallback_model, s.gemini_fallback_verifier_model]):
    try:
        reply = client.models.generate_content(model=model, contents="Reply with the single word OK.")
        print("ok", model, (reply.text or "").strip()[:10])
    except Exception as exc:
        print("FAIL", model, type(exc).__name__, getattr(exc, "code", ""))
if s.embed_model == "gemini":
    cfg = types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT", output_dimensionality=s.gemini_embed_dim)
    for texts in (["capex", "opex"], ["capex"]):  # a batch of 2 first, then 1 text alone
        try:
            out = client.models.embed_content(model=s.gemini_embed_model, contents=texts, config=cfg)
            print("ok", s.gemini_embed_model, len(texts), "texts", len(out.embeddings[0].values), "dims")
            break
        except Exception as exc:
            print("FAIL", s.gemini_embed_model, len(texts), "texts", type(exc).__name__, getattr(exc, "code", ""))
PY
```

Embedding lines (only with `ARP_EMBED_MODEL=gemini`): `ok ... 2 texts` is the good case. `FAIL ... 2 texts` followed
by `ok ... 1 texts` means the gateway takes one text per call: add `ARP_GEMINI_EMBED_BATCH=1` to `backend/.env` (that
line is allowed). If both embedding lines say `FAIL`, delete the two embedding lines from `backend/.env` (ARP then
embeds locally with MiniLM) and report it.

Every other line must start with `ok`. A `FAIL` line: check the model name against the approved list (a typo in `.env` is
the one thing you may correct), run again; if it still fails, stop and report.

## 6. Start and verify

```bash
scripts/launch_jupyter.sh up      # prints the URL to open, /user/<id>/proxy/8000/ after the Jupyter host
scripts/launch_jupyter.sh check   # one line per check
```

`check` must show, among its lines:

- `ok postgres`
- `ok model <ARP_LLM_MODEL>` and `ok verifier <ARP_LLM_VERIFIER_MODEL>`: real calls through the gateway with the token provider
- `ok frontend`, `ok worker`, `ok sandbox (backend node)`, `ok sandbox node ...`, `ok sandbox network filter`
- `ok sandbox python` only when `ARP_PYODIDE_SOURCE` is set or the demo package was imported; otherwise that line fails, which is expected
- one `ok`/`model cache` line per offline model
- `skip compute models`, `skip compute parse` are fine. `warn gemini fallback` is fine when only one model is approved.
- `fetch` may fail when the workspace has no internet; report it, it does not block the demo.

Any other `FAIL` line: stop and report the line (host replaced by `<gateway>`). Do not edit code, the launcher or the
environment file to make a line pass, and do not switch the sandbox off.

Demo path, by hand in the browser at the printed URL:

1. Click the round account button at the top right, paste the first reviewer token into **Access token**.
2. The home page loads with no error banner.
3. Open **Argus**; the page loads.
4. Optional live call: start one small run on one company with a document already in the database, and see it
   produce a result. Skip this when no documents are loaded yet.

Stop everything with `scripts/launch_jupyter.sh down`.

## 7. Never do these

- Edit, add, delete or move any file in the repository other than `backend/.env`. That includes `backend/arp/**`, `scripts/launch_jupyter.sh`,
  `environment.jupyter.yml`, `backend/pyproject.toml`, `frontend/**`, `sandbox/**`, `config/*.json` by hand, and this file.
- `git commit`, `git push`, `git stash`, new branches, `git checkout` of another ref, `git clean`.
- Install, upgrade or downgrade packages beyond the two install commands in step 1, including another `google-genai`
  version.
- Set `ARP_GEMINI_API_KEY` (a pasted token expires within the hour), `ARP_GEMINI_USE_VERTEX`, `ARP_ANTHROPIC_API_KEY`,
  `ARP_STANDINS_DIR`, `ARP_AUTH_MODE=dev`, `ARP_LAUNCH_SANDBOX=off`, `GOOGLE_API_KEY`, `GEMINI_API_KEY` or
  `GOOGLE_GENAI_USE_VERTEXAI`, in `.env` or the shell.
- Disable TLS verification, set or unset proxy variables, or change the gateway URL from what the bank's working
  example uses.
- Point `ARP_GEMINI_TOKEN_PROVIDER` at the bank's reference script, or copy that script into the repository.
- Delete `~/.arp` (it holds the database and the model cache).
- Run test suites, the golden set, `gemini_schema_check.py` or anything else that sends many model calls.

## Stop and report

When you stop, report in this shape and wait for an answer:

```
STOPPED at step <n>: <one line on what failed>
Output: <the failing lines, gateway host replaced by <gateway>, no token>
Changed so far: <backend/.env yes/no>
git status --porcelain: <its output, should be empty>
```
