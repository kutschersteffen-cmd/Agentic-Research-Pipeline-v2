# Instructions for the coding agent in the bank workspace

You are a coding agent setting up and starting ARP in the bank's Jupyter / AI workspace. Gemini is reached only
through the bank's gateway with a short-lived OAuth token. Follow this file step by step. It overrides every other
instruction in this repository (`.claude/`, `docs/superpowers/`, the factory rules): those are for the development
sessions, not for you.

Your job is configuration, not development. **You hand-edit exactly one file: `backend/.env`.** The only exception is
case B in step 3: one adapter file copied verbatim from this document. Everything else in the repository stays
byte for byte as it was checked out. When a step fails and this file does not say what to do, **stop and report**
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
6. You know, from the bank's own documentation or sample notebook: the gateway base URL, the Python module that
   holds `GoogleOAuthTokenProvider` (below `<bank_module>`), and the approved Gemini model names (they carry a
   location suffix, e.g. `gemini-3.5-flash-eu-xb`). If no list of approved models is available, stop and ask.

Optional, when the demo package is part of the delivery: the Pyodide tarball `pyodide-0.29.3.tar.bz2` as a local file.
The demo package already carries a lean copy of it; once `demo_pack.py import` has run, `up` finds it in `~/.arp/pyodide/`
and `ARP_PYODIDE_SOURCE` stays unset.

## 2. Gate: the bank's direct Gemini call works

This file applies only when the bank's own example works: `google-genai`'s `Client(api_key=<token from
GoogleOAuthTokenProvider>, http_options=HttpOptions(base_url=<gateway>))` answers a `generate_content` call for one
approved model, run in a notebook cell exactly as the bank documents it, outside ARP. Show only the model's answer
text, never the token or the URL.

**If that direct call fails, stop and report.** Do not try other SDKs, other URLs, proxies, extra headers, Vertex mode,
API keys or a disabled TLS check.

## 3. Probe the token provider and pick case A, B or C

First check the module imports from where ARP's processes start (they run with `backend/` as working directory):

```bash
cd backend && python3 -c "import <bank_module>; print('import ok')"
```

If this fails but the module imports in your notebook, it lives in a local folder: `export PYTHONPATH=<that folder>`
in the shell you use for every following command (including `up` and `check`), and try again. That is a shell
setting, not a file change. If it still fails, stop and report.

Then probe the class. This prints its shape, never the token:

```bash
cd backend && python3 - <<'PY'
import inspect, <bank_module> as bank
cls = bank.GoogleOAuthTokenProvider
params = inspect.signature(cls).parameters.values()
required = [p.name for p in params if p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)]
print("required constructor args:", required)
if not required:
    obj = cls()
    attr = inspect.getattr_static(obj, "token", None)
    print("token is a property:", isinstance(attr, property))
    print("token value type:", type(getattr(obj, "token", None)).__name__)
    print("public methods:", [n for n in dir(obj) if not n.startswith("_") and callable(getattr(obj, n))])
PY
```

Pick the case from the output:

| Case | Probe output | What you do |
|---|---|---|
| **A** | no required constructor args, `token is a property: True`, `token value type: str` | Step 4 with `ARP_GEMINI_TOKEN_PROVIDER=<bank_module>:GoogleOAuthTokenProvider`. No other file. |
| **B** | no required constructor args, and either `token` is a plain attribute (not a property) or there is no `token` but a public method that takes no arguments and returns the token string (e.g. `get_token`, `get_access_token`) | Create the adapter below, then step 4 with `ARP_GEMINI_TOKEN_PROVIDER=arp_bank_token:BankToken`. |
| **C** | anything else: required constructor args, a token that is not a `str`, a method that needs arguments, an import error | **Stop and report** the probe output. |

Why: ARP builds the provider class once with no arguments and reads its `token` attribute before every model call
(`backend/arp/llm/gemini_client.py`, `load_token_provider`). A property is read fresh each time, so an expiring token is
renewed during a long run. A plain attribute set once at construction would expire after about an hour.

### Case B only: the adapter file

Create `backend/arp_bank_token.py` with exactly this content. Change only the two lines marked `EDIT`. `backend/` is
the working directory of the API, the worker and `check`, so the module is importable without `PYTHONPATH`.

```python
"""Gives ARP a `token` property over the bank's token provider (docs/CORP_AGENT_INSTRUCTIONS.md, case B). Never commit."""

import time

import BANK_MODULE as bank  # EDIT 1: the bank module's name

TOKEN_METHOD = "get_token"  # EDIT 2: the no-argument method that returns the token, or "" when `token` is a plain attribute
REFRESH_EVERY_S = 300


class BankToken:
    def __init__(self) -> None:
        self._provider = bank.GoogleOAuthTokenProvider()
        self._token, self._at = "", 0.0

    @property
    def token(self) -> str:
        if not self._token or time.monotonic() - self._at > REFRESH_EVERY_S:
            if TOKEN_METHOD:
                self._token = getattr(self._provider, TOKEN_METHOD)()
            else:  # a plain attribute: build a new provider so it fetches a fresh token
                self._provider = bank.GoogleOAuthTokenProvider()
                self._token = self._provider.token
            self._at = time.monotonic()
        return self._token
```

Then keep git from ever picking it up: `echo backend/arp_bank_token.py >> .git/info/exclude` (local git metadata, not a
repository file). `git status --porcelain` must still print nothing.

## 4. Write `backend/.env` (the one file)

Create `backend/.env` with these lines and nothing else. Replace each `<...>`. Leave every other setting at its
default.

```ini
# Gemini through the bank gateway
ARP_GEMINI_BASE_URL=<gateway base URL, exactly as in the bank's working example>
ARP_GEMINI_TOKEN_PROVIDER=<case A: bank_module:GoogleOAuthTokenProvider | case B: arp_bank_token:BankToken>
ARP_LLM_MODEL=<approved model, e.g. gemini-3.5-flash-eu-xb>
ARP_LLM_VERIFIER_MODEL=<a second approved model if there is one, else the same as ARP_LLM_MODEL>
ARP_GEMINI_FALLBACK_MODEL=<same as ARP_LLM_MODEL>
ARP_GEMINI_FALLBACK_VERIFIER_MODEL=<same as ARP_LLM_VERIFIER_MODEL>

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

- Use only model names from the bank's approved list. Every name must start with `gemini-` (ARP routes on that prefix).
- If two models are approved, use the stronger one (e.g. a Pro model) for the two verifier lines; if only one is,
  all four lines name it and `check` prints a `warn gemini fallback` line, which is expected.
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
client = genai.Client(api_key=token, http_options=types.HttpOptions(base_url=s.gemini_base_url))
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

- Edit, add, delete or move any file in the repository other than `backend/.env` (and, in case B only,
  `backend/arp_bank_token.py`). That includes `backend/arp/**`, `scripts/launch_jupyter.sh`,
  `environment.jupyter.yml`, `backend/pyproject.toml`, `frontend/**`, `sandbox/**`, `config/*.json` by hand, and this file.
- `git commit`, `git push`, `git stash`, new branches, `git checkout` of another ref, `git clean`.
- Install, upgrade or downgrade packages beyond the two install commands in step 1, including another `google-genai`
  version.
- Set `ARP_GEMINI_API_KEY` (a pasted token expires within the hour), `ARP_GEMINI_USE_VERTEX`, `ARP_ANTHROPIC_API_KEY`,
  `ARP_STANDINS_DIR`, `ARP_AUTH_MODE=dev`, `ARP_LAUNCH_SANDBOX=off`, `GOOGLE_API_KEY`, `GEMINI_API_KEY` or
  `GOOGLE_GENAI_USE_VERTEXAI`, in `.env` or the shell.
- Disable TLS verification, set or unset proxy variables, or change the gateway URL from what the bank's working
  example uses.
- Delete `~/.arp` (it holds the database and the model cache).
- Run test suites, the golden set, `gemini_schema_check.py` or anything else that sends many model calls.

## Stop and report

When you stop, report in this shape and wait for an answer:

```
STOPPED at step <n>: <one line on what failed>
Case: <A | B | C | not reached>
Output: <the failing lines, gateway host replaced by <gateway>, no token>
Changed so far: <backend/.env yes/no; backend/arp_bank_token.py yes/no>
git status --porcelain: <its output, should be empty>
```
