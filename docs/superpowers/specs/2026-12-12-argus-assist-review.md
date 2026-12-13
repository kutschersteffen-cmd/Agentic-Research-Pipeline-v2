# Argus assist on step 3, desk hand-offs and Review polish

Status: Approved. Self-approved by the spec thread on 2026-12-12 under the owner's standing rule (spec approval after all spec-critic findings are resolved; three critic passes, 27 findings fixed, third pass "Ready for approval"). Items chosen by the owner on 2026-12-12, 22:49 UTC (B8, F4 to F10 of his list).
Slug: `argus-assist-review`
Risk: `risk:normal` (API and UI; no migration, no change to the extraction pipeline, no golden-set path)
Size: `M`, four slices, one PR each. Each PR says `Spec: argus-assist-review`. The Acceptance table has a Slice column; a
slice's PR body carries a `Rows:` line (`.github/scripts/holdout_rows.py`) listing its own slice's IDs plus AC-1 to AC-20b,
comma-separated, no ranges; AC-49b goes in the `Rows:` line of whichever of slices 3 and 4 merges second. Slice 1 merges
first; slices 2, 3 and 4 then run in parallel.

## Summary

The plan "Argus and Research Desk: implementation plan" (Claude Doc `HEt7XAniY3yB5Gnj5JyMRM`, PRs 8 and 9 of its "Slices
and order" table) left eight items open on v2 `main` `bc51aac`, checked on 2026-12-12:

| # | Open item | What `main` has today |
|---|-----------|------------------------|
| B8 | Ask ARP for step 3: draft fields, profile advice | `POST /api/argus/flows/{id}/assist` takes `step` 1, 2 or 5 only (`AssistIn.step: Literal[1, 2, 5]`) |
| F4 | Step 2 "Open in Research Desk" carries the flow | `ArgusDocuments` links `#/argus/desk?flow=<id>`; `DeskStart` never reads `flow` |
| F5 | "Send to full extraction" in a desk chat | `POST /api/argus/flows/from-desk` exists (fields only, no companies); no client call, no button |
| F6 | An Orb chat on step 3 with chips | Step 3 (`ArgusSchema`) has the "Describe it in words" box only |
| F7 | Step 4 shows the profile | Step 4 is `#/argus/monitor/<run>` (`ArgusMonitor`); it shows no profile |
| F8 | Ask card on step 5 | Step 5 is `#/argus/review/<run>` (`ArgusReview`); the old `ReviewBar` lives on `ArgusResults`, which no route shows |
| F9 | A note with a decision | `ArgusReview.decide` always sends `comment: null` |
| F10 | Review keys only in the queue | `ArgusReview` listens on `document` for ↑ ↓ J K A R O E |

This spec closes all eight for analysts using Argus and Research Desk. Nothing is applied without a click: every agent
proposal is a button.

Design rules (owner's, unchanged): Marine (dark) and Schneeweiß (light) themes; amber means a person must act; blue (agent
colour, `--arp-run`) means an agent is working; grey/ink is settled; UI text in English; no thick bar on one side of a box.

## What changes

### Slice 1: backend (B8, plus what F5 and F8 need)

1. **Step 3 in the flow assist.** `AssistIn` becomes `{step: Literal[1, 2, 3, 5], message: str | None = None}`.
   `message` is stripped and may hold at most 500 characters after the strip, checked on every step (`422` otherwise).
   On step 3 a non-empty `message` asks for fields, an empty or missing one asks for profile advice. On steps 1, 2 and 5
   `message` is ignored and the answer is what it is today. On step 3 the answer's `message` is always the template (no model wording), like step 5.
2. **`AssistAction`** gains kinds and optional members: `kind: Literal["edit_company", "find_documents", "add_field",
   "use_profile"]`, `company_id: str | None = None` (set for the first two kinds, as today), `field: FieldDefinition | None
   = None` and `rules: list[FieldRule] = []` (for `add_field`), `profile: str | None = None` (for `use_profile`).
3. **Step 3 with a message: draft fields.** The flow's current schema is the registry schema of `flow.schema_choice`
   (no choice: a schema with no fields). The server calls `draft_schema(message, llm)`, drops every drafted field whose
   name equals (case-insensitively, after strip) a field name of the current schema, gives the kept fields the temporary
   ids `fld_new_1`, `fld_new_2`, … in drafted order, then calls `suggest_rules` on the current schema plus the kept
   fields. Helper fields are not offered, and a suggested rule that refers to a helper field is dropped. Afterwards each
   temporary id is replaced by a fresh `new_id("fld")`, in the field and in every reference inside its rules (field ids
   are global in the field registry). Each kept field becomes one action `{kind: "add_field", label: "+ Add <name>",
   field, rules}`, where `rules` are the kept suggested rules whose `field_id` is that field. `issues` = number of kept fields. Template:
   - n ≥ 1: `I drafted <n> field<s>: <names joined with ", ">. Add the ones you want; nothing is saved until you save the schema.`
     (`field` when n = 1, else `fields`)
   - n = 0: `I could not draft a new field from that. Name the value and its unit, for example grid capex in EUR m.`
   - Any exception raised by `draft_schema` or `suggest_rules`: `502` with detail `Drafting fields failed. Try again.`
   Nothing is stored by this call: the flow and the schema registry are unchanged.
4. **Step 3 without a message: profile advice.** Profile settings are the stored ones; the flow's `settings.overrides`
   are ignored here. The picked profile P is the flow's `settings.profile` if the profile
   store holds it, else the store's default (`ProfileStore.default()`, `Standard` when the store is empty). Golden-set
   results are read from the JSON document namespace `argus_profile_tests` (`app_documents`), key = profile name, value
   `{"cases": int, "hits": int, "seconds": float, "cost_usd": float, "ran_at": "<ISO 8601>"}`; a document that does not
   parse is skipped. This spec only reads that namespace; plan PR 13 (`POST /api/argus/profiles/{id}/test`) writes it.
   The template is these sentences joined with one space:
   - `<P> reads up to <passages_per_field> passages per field in <mode> mode with <model>.` (`<model>` is the profile's
     `model`, or `the default model` when it is null)
   - with a result for P: `<P>: <hits> of <cases> golden-set cases right in <seconds rounded to whole> s for $<cost_usd, 2 decimals> (<ran_at date, YYYY-MM-DD>).`;
     without: `No golden-set result is stored for <P> yet.`
   - when P has a result and another profile Q of `ProfileStore.list()` has a parsable result with more hits (the most
     hits; ties: lower `cost_usd`, then name A→Z): `<Q> got <hits> of <cases> in <seconds rounded to whole> s for
     $<cost_usd, 2 decimals>.` and one action
     `{kind: "use_profile", label: "Use <Q>", profile: "<Q>"}`.
   `issues` = number of actions (0 or 1).
5. **Ask card for a run.** New `POST /api/argus/runs/{run_id}/assist` (role `analyst`, no body) returns `AssistOut` with
   exactly what step 5 of the flow assist computes, for that run's open value items. `404` `Run not found` when the run
   store has no manifest for `run_id`.
6. **`from-desk` takes the chat's companies.** `POST /api/argus/flows/from-desk` also fills `flow.companies` from the chat's
   scope: every scope item is expanded in scope order and duplicate keys (case-insensitive) are dropped. A `company` item
   gives `CompanyRef(company_id=<ref>, name=<ref>)`; a `universe` item gives a copy of each row of that saved universe
   file (`CompanyRef` with its own name, ticker, CIK, ISIN, ...); in both, a key the register knows (`registry_entities()`
   in `arp.research_desk.uploads`) takes the register's company id as `entity_id` and its name. A `run` item gives a copy of
   each of that run's own `CompanyRef`s (`RunStore.load_companies`), names included. The new flow's `step` is `3` and `started_from` stays `Research Desk`. Everything else of that endpoint
   stays (schema saved and released, `desk_chat` set, 404 for another user's chat, 422 for no fields).
6a. **Generated types.** Slice 1 changes response models, so it commits the regenerated `frontend/src/api/openapi.json`
   and `schema.gen.ts` and the type fixes `tsc -b` asks for (step 1 and 2 handlers read `company_id` as `string | null`).
   The new client calls (13a) come with the slices that use them.

### Slice 2: Orb chat on step 3 (F6)

7. Step 3 (`#/argus/<flow>/3`) shows an `OrbChat` (`components/argus/OrbChat.tsx`) above the two schema columns:
   `context` `Fields and settings`, placeholder `Add a field, e.g. grid capex`, phase `WORKING` while an assist call runs,
   else `READY`. Asking sends `POST /api/argus/flows/<flow>/assist` `{step: 3, message: <text>}`.
8. Under the ask box two chips (`button.secondary`): `+ Field` puts `Add a field for ` in the ask box and focuses it
   (OrbChat `prefill`, nothing sent); `Why <P>?` (P = the profile shown in the step's PROFILE select, `Standard` before
   profiles load) sends `{step: 3}` with no message.
9. The answer's `message` is the OrbChat `say` line. Each `add_field` action is a button `+ Add <name>`; with two or more,
   a last button `Add all`. Pressing `+ Add <name>` appends that field (with its `rules`) to the step's unsaved draft, the
   same draft the "Add field" button edits: started from the shown schema when there is no draft, or a new schema named
   after the ask text (first 60 characters) when nothing is chosen. The action's `rules` go onto that field as accepted
   rules, not as waiting suggestions, so the `Save as …` button stays enabled. The button then reads `Added <name>` and is disabled.
   Nothing is saved until the existing `Save as …` button is pressed. A `use_profile` action is a button `Use <Q>` that
   picks Q exactly like choosing Q in the PROFILE select. A failed call shows `role="alert"` text with the response's
   `detail` under the ask box.
10. The "Describe it in words" box, the `Draft fields` button and everything else on step 3 stay as they are.

### Slice 3: Research Desk hand-offs (F4, F5)

11. **`DeskStart` reads the hash query** (`useLocation().search`; `HashRouter` keeps `?…` out of `pathname`):
    - `?flow=<id>`: `GET /api/argus/flows/<id>`; the scope becomes one `company` item per flow company that has at least
      one flow file with `duplicate_of` null and `state` `kept` (`ref` its `company_id`, `label` its name), or every flow
      company when none has such a file; at most the first 50 (the desk's scope limit). A company the desk does not know
      is found out only when the scope is saved: the existing `422` `Unknown company: <ref>` then shows as today's error. A banner `section[aria-label="From an extraction"]` reads
      `From an extraction: <n> companies with <m> documents.` (`<n>` = chips set, `<m>` = their kept files; `company` when n = 1, `document`
      when m = 1). A `404` shows `role="alert"` `That extraction was not found.` and the scope stays empty.
    - `?run=<id>`: the scope becomes `[{kind: "run", ref: <id>, label: "Run <first 8 characters of id>"}]` and the banner
      reads `From run <first 8 characters>: its companies.`
    - The scope stays editable; the first question creates the chat as today.
12. **`DeskChat` "Send to full extraction".** When the chat's shown turn has `status` `done`, a button
    `Send to full extraction` shows under the answer. Pressing it: `POST /api/schemas/draft` `{criteria_text: <that turn's
    question>}`, then `POST /api/argus/flows/from-desk` `{chat_id, fields}` with each drafted field mapped to `{field_id,
    name, description, type: data_type, unit}`, then the hash becomes `#/argus/<flow_id>/3`. While it runs the button reads
    `Drafting fields…` and is disabled. A failure shows `role="alert"` `Could not send to extraction: <detail>` and stays on
    the chat.
13a. **Client.** `api.flowAssist(flowId, step: 1 | 2 | 3 | 5, message?)` (slice 2), `api.flowFromDesk(chatId, fields)`
    (slice 3) and `api.runAssist(runId)` (slice 4); each new or changed call gets its line in `frontend/src/api/contract.ts`.

### Slice 4: Monitor and Review (F7, F8, F9, F10)

13. **Profile on step 4.** `ArgusMonitor`'s head crumbs for a run read `<run_id> · <label> · Profile <name>`, where
    `<name>` is the manifest's `params.settings_profile`, or `Standard` when it is missing (as `lib/argusStart.ts` reads it).
14. **Ask card on step 5.** `ArgusReview` with a run id calls `POST /api/argus/runs/<run>/assist` on load and after each
    decision. When `issues` > 0, a `section.card[aria-label="Ask ARP"]` above the pills shows `message` and two buttons:
    `Show the <issues>` (the table then holds only the items whose `item_key` is in `quick_keys`, and the button becomes
    `Show all`, which undoes it; the filter applies on top of the selected pill, stays on when a pill is chosen, and always
    uses the latest `quick_keys`) and `Ask about these results` (hash `#/argus/desk?run=<run>`). Without a run id, or when
    the call fails or `issues` is 0, no card shows.
15. **Decision note.** The item panel (`components/review/ItemPanel.tsx`) gets a `textarea` labelled `Note (optional)`,
    `maxLength` 1000, above its decision buttons. Every decision (button or key) sends the stripped note as `comment`, or
    `null` when it is empty. The note empties when another item is chosen.
16. **Keys only in the queue.** The `document` keydown listener goes. One `onKeyDown` on the queue
    (`div.rv-table[role="group"][aria-label="Open items"]`) handles, when `plainKey(e)` holds: `J` or ↓ next row, `K` or
    ↑ previous row (the new row takes focus), `A` approve, `R` reject, `E` opens Override. `O` no longer opens Override.
    Outside the queue (item panel, note, pills, page body) these keys do nothing. On load, when the queue has rows and
    focus is on `body`, the chosen row takes focus; after a decision the next chosen row takes focus.

## Non-goals

- Not plan PRs 4, 5, 6, 10 to 14 (desk uploads, Overview desk card, multi-company ledger, page numbers, walkthrough
  roll-up, new profile keys, profile test endpoint, run review agent). Only the read of `argus_profile_tests` is here.
- No change to `draft_schema`, `suggest_rules`, their prompts or the extraction pipeline.
- No migration, no new dependency. `ArgusResults.tsx`, `ReviewBar.tsx` and `ArgusExtract.tsx` are not shown by any
  route today; they stay (mention, don't delete).
- No undo of a decision, no note on the Home queue.

## Supersedes

- `app-layout-linear` AC-77 (press `O` opens Override): replaced by AC-40 (`E`). AC-75 and AC-76 hold only with focus in
  the queue (AC-38, AC-39); their holdouts that press `A`/`R` with focus on `body` are retired with this spec.

## Acceptance

Fixtures: the e2e stack (`backend/scripts/e2e_stack.sh up`) with `ARP_STANDINS_DIR` set, so `draft_schema` (and
`POST /api/schemas/draft`) is answered by `$ARP_STANDINS_DIR/model/_SchemaDraft.json` and `suggest_rules` by
`model/RuleSuggestions.json`; "the draft stand-in fails" means `_SchemaDraft.json` holds `{"error": "down"}`. Analyst
token `t_analyst1`. Profile and test documents (`argus_profiles`, `argus_profile_tests`) are written and cleared by the
test directly in `app_documents` through `JsonDocumentRepo`, the way e2e tests seed the run store. F-flow: a flow F with
companies `ACME` (name `Acme`, a company with UNIVERSE identifier `ACME` and a documents folder, one file with `state`
`kept`) and `BETA` (a company named `Beta` with UNIVERSE identifier `BETA`, no documents folder, no file), and a released schema v1 with one field `Total capex`. F-profiles: profiles stored as
`{default, settings}` under their names: `Standard` (default; `standard_settings()` with `passages_per_field` 8) and
`Precise` (`standard_settings()` with `mode` `max`, `passages_per_field` 20);
`argus_profile_tests` holds `Standard` `{cases: 50, hits: 41, seconds: 192.4, cost_usd: 0.84, ran_at: "2026-12-10T08:00:00Z"}`
and `Precise` `{cases: 50, hits: 46, seconds: 474.0, cost_usd: 2.1, ran_at: "2026-12-11T08:00:00Z"}`. F-draft: `_SchemaDraft.json`
returns fields `Grid capex` (number, `EUR m`) and `Total capex`; `RuleSuggestions.json` holds
`{"output": {"rules": [{"field_id": "fld_new_1", "rule": {"rule_id": "r1", "kind": "series", "field": "<field id of v1's Total capex>", "years": 3}}], "helper_fields": []}}` (a rule never names its own field). F-run: an extraction run R with 3 open value items, 2 of them quick yes (score ≥ 0.8, one citation, no
`verifier_disagrees`), `params.settings_profile` `Standard climate`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | F-flow, F-draft | `POST /api/argus/flows/F/assist` `{"step": 3, "message": "grid capex"}` | 200; `issues` 1; `actions` is one item with `kind` `add_field`, `label` `+ Add Grid capex`, `field.name` `Grid capex`, `field.unit` `EUR m` | holdout |
| AC-2 | 1 | The same | The same call | `message` is `I drafted 1 field: Grid capex. Add the ones you want; nothing is saved until you save the schema.` | holdout |
| AC-3 | 1 | The same | The same call, twice | `field.field_id` starts with `fld_` (not `fld_new_`), is not a field id of v1, and differs between the two answers; `rules` has 1 `series` rule whose `field` is v1's `Total capex` field id | holdout |
| AC-4 | 1 | The same | `GET /api/argus/flows/F` and `GET /api/schemas` before and after the call | Both bodies are equal before and after | holdout |
| AC-5 | 1 | F-flow; `_SchemaDraft.json` returns only a field `total capex` | `{"step": 3, "message": "capex"}` | `issues` 0; `actions` `[]`; `message` `I could not draft a new field from that. Name the value and its unit, for example grid capex in EUR m.` | holdout |
| AC-6 | 1 | F-flow; the draft stand-in fails | `{"step": 3, "message": "grid capex"}` | 502; `detail` `Drafting fields failed. Try again.` | holdout |
| AC-7 | 1 | F-flow | `{"step": 3, "message": "<501 × x>"}` and `{"step": 1, "message": "<501 × x>"}` | 422 for each | holdout |
| AC-8 | 1 | F-flow, F-profiles, flow profile `Standard` | `{"step": 3}` | `message` `Standard reads up to 8 passages per field in normal mode with the default model. Standard: 41 of 50 golden-set cases right in 192 s for $0.84 (2026-12-10). Precise got 46 of 50 in 474 s for $2.10.` | holdout |
| AC-9 | 1 | The same | The same call | `issues` 1; `actions` is `[{kind: "use_profile", label: "Use Precise", profile: "Precise", …}]` | holdout |
| AC-10 | 1 | F-flow, F-profiles, flow profile `Precise` | `{"step": 3}` | `issues` 0; `actions` `[]`; `message` ends `Precise: 46 of 50 golden-set cases right in 474 s for $2.10 (2026-12-11).` | holdout |
| AC-11 | 1 | F-flow, profile store empty, `argus_profile_tests` empty | `{"step": 3}` | `message` ends `No golden-set result is stored for Standard yet.`; `issues` 0 | holdout |
| AC-12 | 1 | F-flow, F-profiles; the `Standard` test document is `{"cases": "x"}` | `{"step": 3}` | 200; `message` contains `No golden-set result is stored for Standard yet.` | holdout |
| AC-13 | 1 | F-flow | `{"step": 1, "message": "anything"}` and `{"step": 1}` | Both 200 with equal bodies | holdout |
| AC-14 | 1 | F-flow | `{"step": 4}` | 422 | holdout |
| AC-15 | 1 | F-run | `POST /api/argus/runs/R/assist` | 200; `issues` 2; `quick_keys` holds the 2 quick items' keys; `message` `2 of the 3 open values only need a yes: high score, one passage, second model agrees. Want to go through those first?` | holdout |
| AC-16 | 1 | No run `NOPE` | `POST /api/argus/runs/NOPE/assist` | 404; `detail` `Run not found` | holdout |
| AC-17 | 1 | F-run, token `t_viewer1` | `POST /api/argus/runs/R/assist` | 403 | holdout |
| AC-18 | 1 | F-flow's companies; a desk chat C of `t_analyst1` with scope `[company ACME, company BETA]`, plus a universe item whose file lists `acme` | `POST /api/argus/flows/from-desk` `{chat_id: C, fields: [{field_id: "f1", name: "Grid capex"}]}` | 201; `companies` names are `["Acme", "Beta"]` in that order; `step` 3; `started_from` `Research Desk` | holdout |
| AC-19 | 1 | A desk chat C with scope `[run R]`; R's companies are `CompanyRef`s named `Acme` and `Beta` | The same call | `companies` names are `["Acme", "Beta"]` | holdout |
| AC-20 | 1 | Must not change: a chat of `t_approver1` | `t_analyst1` calls from-desk with it | 404 `Chat not found` | holdout |
| AC-20b | 1 | Must not change: the analyst's own chat | from-desk with `fields` `[]` | 422 | holdout |
| AC-21 | 2 | F-flow, F-draft, F-profiles | Open `#/argus/F/3` | A `section[aria-label="Ask ARP"]` reads `Ask ARP · Fields and settings`, with an input whose label is `Add a field, e.g. grid capex`, above the schema columns | holdout |
| AC-22 | 2 | The same | Type `grid capex`, press `Ask` | One `POST /api/argus/flows/F/assist` with body `{"step": 3, "message": "grid capex"}`; a button `+ Add Grid capex` shows; no `Add all` button | holdout |
| AC-23 | 2 | The same, after AC-22 (journey) | Press `+ Add Grid capex`, then `Save as v2`, reload | The button read `Added Grid capex` and was disabled; after reload the chosen schema is v2 with fields `Total capex` and `Grid capex` | holdout |
| AC-24 | 2 | The same as AC-22 | Press `+ Add Grid capex`, reload without saving | No `POST /api/schemas` was sent; the chosen schema is still v1 | holdout |
| AC-25 | 2 | The same | Press `+ Field` | The ask input holds `Add a field for ` and has focus; no assist request was sent | holdout |
| AC-26 | 2 | The same, flow profile `Standard` | Press `Why Standard?` | One assist request with body `{"step": 3}`; the AC-8 message shows; a button `Use Precise` shows | holdout |
| AC-27 | 2 | After AC-26 | Press `Use Precise`, reload | The PROFILE select shows `Precise`; the chip reads `Why Precise?` | holdout |
| AC-28 | 2 | The draft stand-in fails | Ask `grid capex` | `role="alert"` text `Drafting fields failed. Try again.` under the ask box | holdout |
| AC-29 | 2 | The same as AC-21, Marine and Schneeweiß, 1440 and 390 wide | Look at step 3 while an ask runs and after | The Orb shows the blue working state only while the call runs; chips are neutral (no amber); no horizontal scroll at 390 | evaluator |
| AC-30 | 2 | Must not change | Type in "Describe it in words", press `Draft fields` | One `POST /api/schemas/draft` with `criteria_text` the typed text, as today | holdout |
| AC-30b | 2 | F-flow, F-draft with `_SchemaDraft.json` returning `Grid capex` and `Opex` | Ask `capex`, press `Add all`, then `Save as v2`, reload | Both buttons read `Added …`; after reload v2 has 3 fields | holdout |
| AC-30c | 2 | A flow with companies and no schema chosen, F-draft | Ask `grid capex`, press `+ Add Grid capex`, then `Save as a draft schema`, reload | The chosen schema's name is `grid capex` and it has the field `Grid capex` | holdout |
| AC-31 | 3 | F-flow | Open `#/argus/desk?flow=F` | Scope chips are exactly `Acme`; the banner reads `From an extraction: 1 company with 1 document.` | holdout |
| AC-32 | 3 | The same (journey) | Ask `What is Acme's capex?` | `PUT /api/desk/chats/<id>/scope` body `items` is `[{kind: "company", ref: <Acme's company_id>}]`; the hash becomes `#/argus/desk/<id>` | holdout |
| AC-31b | 3 | A flow G with companies `ACME` and `BETA` and no kept file | Open `#/argus/desk?flow=G` | Scope chips `Acme`, `Beta`; banner `From an extraction: 2 companies with 0 documents.` | holdout |
| AC-33 | 3 | No flow `NOPE` | Open `#/argus/desk?flow=NOPE` | `role="alert"` `That extraction was not found.`; no scope chip | holdout |
| AC-34 | 3 | Run `R1234567890` | Open `#/argus/desk?run=R1234567890` | One scope chip `Run R1234567`; the banner reads `From run R1234567: its companies.` | holdout |
| AC-35 | 3 | A chat of `t_analyst1` with scope `[company ACME]` and one `done` turn, question `Grid capex 2025?`; F-draft | Open the chat, press `Send to full extraction` (journey) | One `POST /api/schemas/draft` `{criteria_text: "Grid capex 2025?"}`, then one `POST /api/argus/flows/from-desk` whose `fields` names are `["Grid capex", "Total capex"]`; the hash becomes `#/argus/<new flow>/3`; after reload step 3 shows the `FROM RESEARCH DESK` banner and company `Acme` is in step 1 | holdout |
| AC-36 | 3 | A chat whose shown turn is `running` | Open it | No `Send to full extraction` button | holdout |
| AC-37 | 3 | As AC-35, `from-desk` intercepted with 500 `{"detail": "boom"}` | Press the button | `role="alert"` `Could not send to extraction: boom`; the hash is unchanged | holdout |
| AC-38 | 4 | F-run | Open `#/argus/review/R`, click the first row, press `A` | One decision request with `decision` `approve`, `reason_code` `confirmed` | holdout |
| AC-39 | 4 | The same | Click the first row, press `R` | One decision request with `decision` `reject`, `reason_code` `other` | holdout |
| AC-40 | 4 | The same | Click the first row, press `E`, type `61.0`, confirm | One decision request with `decision` `correct` and `corrected_value.value` `61.0` (string or number) | holdout |
| AC-41 | 4 | The same | Click the first row, press `J`, then `K` | After `J` the second row is chosen and focused; after `K` the first | holdout |
| AC-42 | 4 | The same | Click the `Needs you` pill (already pressed; focus stays on the pill), press `A`, `R`, `E`, `J` | No decision request; the chosen row is unchanged; no Override form | holdout |
| AC-43 | 4 | The same | Click the first row, press `O` | No Override form opens; no request | holdout |
| AC-44 | 4 | The same | Focus `Note (optional)`, type `see p. 12`, press `A` | No decision request (the key typed into the note) | holdout |
| AC-45 | 4 | The same (journey) | Type `see p. 12` in `Note (optional)`, press `Approve` | The decision request's `comment` is `see p. 12`; the next row is chosen and focused; its note is empty | holdout |
| AC-46 | 4 | The same | Press `Approve` with an empty note | The decision request's `comment` is `null` | holdout |
| AC-47 | 4 | F-run | Open `#/argus/review/R` | A `section[aria-label="Ask ARP"]` shows the AC-15 message and buttons `Show the 2` and `Ask about these results` | holdout |
| AC-48 | 4 | The same | Press `Show the 2`, then `Show all` | After the first press the table has 2 rows and the button reads `Show all`; after the second, 3 rows | holdout |
| AC-49 | 4 | The same | Press `Ask about these results` | The hash is `#/argus/desk?run=R` | holdout |
| AC-49b | 3, 4 | F-run (journey; runs in the slice that merges last of 3 and 4) | Open `#/argus/review/R`, press `Ask about these results`, ask `What changed?`, reload | `PUT /api/desk/chats/<id>/scope` `items` is `[{kind: "run", ref: "R"}]`; the hash is `#/argus/desk/<id>`; after reload the chat shows one scope item for run R | holdout |
| AC-50 | 4 | Open `#/argus/review` (no run id) | Read the page | No `section[aria-label="Ask ARP"]`; no request to `/api/argus/runs/*/assist` | holdout |
| AC-51 | 4 | F-run | Approve one quick item | A second `POST /api/argus/runs/R/assist` is sent; the card's message is `1 of the 2 open values only need a yes: high score, one passage, second model agrees. Want to go through those first?`; the button reads `Show the 1` | holdout |
| AC-52 | 4 | F-run | Open `#/argus/monitor/R` | The head crumbs end `· Profile Standard climate` | holdout |
| AC-53 | 4 | A run without `params.settings_profile` | Open `#/argus/monitor/<run>` | The head crumbs end `· Profile Standard` | holdout |
| AC-54 | 4 | F-run, Marine and Schneeweiß, 1440 and 390 | Look at Review with the Ask card and a note typed | The card has no amber; the note field and card fit without horizontal scroll at 390; focus ring visible on the focused row | evaluator |
| AC-55 | 4 | Must not change: F-run, the first row focused | Press ↓ | The second row becomes the chosen row (as app-layout-linear AC-74) | holdout |
