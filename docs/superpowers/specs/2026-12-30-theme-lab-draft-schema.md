# Theme Lab: draft and approve the schema of a theme

Status: Approved by the owner on 2026-12-30
Slug: `theme-lab-draft-schema`
Risk: `risk:normal`. No new table or column, no Alembic revision, no new dependency, no model call.
Size: `M`, two slices, one PR each: 1 backend, 2 the window. Each PR says `Spec: theme-lab-draft-schema` and has a line `Rows:` with its ids from "Slices".
Order: after slice 2 of `2026-12-30-theme-lab-three-pages.md`, which gives the Theme Machine and the button "Schema". It does not depend on slices 3 to 5 of that spec.

## Summary

For analysts who set up a theme. Today ARP builds a schema of 16 values per activity by itself and releases it with the theme. Nobody chooses the values, and changing them means leaving Theme Lab for the Schema Workbench.
After this change the analyst opens the schema in a window on the Theme Machine, sees in four groups what ARP can ask about each activity and what it means, switches groups or single values on and off for all activities or for one, checks the exact fields and rules, and approves the schema. Only then does the theme go on to its companies.

The owner's words of 2026-12-30:

- 13:00: "sortieren und zu gruppen zusammenfassen, die man entweder komplett anschalten kann oder einzelne aspekte davon"
- 13:06: "für jede aktivität aus dem graphen muss die selektion gemacht werden"
- 13:16: "füge wieder settings ein die "global" gelten, dh für alle aktivitäten darunter. Wenn andere einstellungen vorgenommen werden auf der aktivitäten ebene, gelten diese"
- 13:35: "bei jedem approved click sollte klarer werden, dass es tatsächlich passiert ist"
- 13:37: a button "Draft Schema" that opens a window, "Next: Companies" only outlined before the approval
- 13:50: a second view "näher dran am schema das konsumiert wird", and a place for more rules
- 10:48: "Schema wählen oder ausfüllen. Inputs sind die Informationen aus dem theme graph."

Prototype: https://claude.ai/artifact/Lncio6vxx9xMWo4STTXgsX, 1 Theme Machine, button "Draft Schema". Where the prototype and this spec differ, this spec wins; the differences are at the end of "Decisions".

## Decisions

1. **The theme and the schema are approved one after the other.** The approval of the theme stays as it is and now leaves a draft of the schema. A person with the role approver approves it in the window. The schema needs no second person, as in the Schema Workbench today.
2. **One schema, one draft.** The window and the Schema Workbench work on the same draft of `sch_<theme>_v<version>` in the same register. There is no second copy that could differ. Only the choice "on or off" is kept beside it, because a value that is off is not in the schema.
3. **A value that is off is not in the schema**, so no run can read it. Switched on again it comes back with the checks and rules it had.
4. **Switching a value off never changes which companies a search finds.** The search words of an activity come from the activity and the graph.
5. **The values are the same for every activity**, so companies and quarters can be compared. Two more come only from the graph: the parts and the materials of this activity.
6. **Preset "Recommended"**: all but OpEx share, R&D intensity and R&D spend amount. "As today": the 16 of today. "All", "None".
7. **Rules and field settings are those of the Schema Workbench**, with its forms. New is only that a rule can be added for all activities at once.
8. **No run reads the new values yet.** That comes with the next spec, together with the values in Review and the classification. Until then the window says so.

Differences from the prototype: the theme is approved before the window can change anything; the theme text and its sources are not part of this approval; CapEx share is in "Recommended", because the classification needs it; values that belong to businesses under pressure wait for the plan on gains and losses.

## Non-goals

- Reading the values in a run, their review, "Values" and "Classification" (next spec).
- Businesses under pressure, impact, and the values only they have (own plan).
- A text about the theme with its sources (own spec with the Theme Graph).
- Calculated values such as order cover. The formula rules of the Workbench stay.
- Changing the Schema Workbench, except where a sentence below says so.

## Slice 1: values, groups and the draft

**The values.** `arp/research/taxonomy_schema.py` gets one list of values. Each has a key, a group, a name, a type and what ARP is told to look for. The id of a field stays `<theme>_<activity>_<key>`. The 16 of today keep their ids, names, words and instructions, so an existing schema keeps its content.

| Group (`id`) | Question |
|---|---|
| Business activity (`business`) | How big is this business today? |
| Early signals (`early`) | What is coming before it shows in revenue? |
| Growth and orders (`growth`) | Is the business growing or shrinking, and who invests? |
| Technology and materials (`technology`) | What does it make itself, and what does it depend on? |

"Name" and "Meaning" are what the window shows; the stored name of the field and its instruction stay as they are. ° marks the ones that are not in "Recommended".

| Group | Key | Name | Meaning |
|---|---|---|---|
| business | `revenue_pct` | Revenue share | A stated share of revenue from this activity. Never estimated. |
| | `revenue_amount` | Revenue amount | The stated amount for this activity, with currency and year. Company totals do not count. |
| | `stage_commercial` | On the market | Does the company sell it? Yes only if a quote shows ongoing sales or series production. |
| early | `milestone` | Most advanced milestone | Lab, pilot, demonstration, first commercial or series production. |
| | `stage_ideation` | Research stage | Is the company still researching this? Yes only if a quote shows research, a prototype or lab work. |
| | `stage_innovation` | Pilot stage | Is the company trying it out? Yes only if a quote shows a pilot, a demonstrator or a first order. |
| | `rd_programme` | Named R&D programme | Name and purpose of an R&D programme tied to this activity. |
| | `rd_pct` ° | R&D intensity | Stated R&D spend as a share of revenue, only with R&D for this activity. |
| | `rd_amount` ° | R&D spend amount | The stated amount for this activity, with currency and year. Company totals do not count. |
| | `partnerships` | Partnerships, grants, offtake agreements | Each stated partnership, grant or offtake agreement for this activity. |
| | `news_momentum` | Recent events | Launches, investments, expansions and orders, with their date. |
| growth | `backlog` | Orders / backlog | The stated amount for this activity, with currency and year. |
| | `order_intake` new | Order intake | Orders won in the year for this activity, with currency and year. |
| | `revenue_change_pct` new | Change of revenue | How much the revenue of this activity grew or fell in the year. |
| | `capacity` | Installed or planned capacity | The capacity with its unit, and whether it is installed or planned. |
| | `capacity_change_pct` new | Change of capacity | How much the capacity for this activity grew or shrank in the year. |
| | `volume` new | Volume produced or sold | The stated volume for this activity, with unit and year. |
| | `volume_change_pct` new | Change of volume | How much more or less of it the company sold in the year. |
| | `margin_change` new | Change of margin | Change of the margin of this activity in percentage points. |
| | `capex_amount` | CapEx / investment amount | The stated amount for this activity, with currency and year. Company totals do not count. |
| | `capex_pct` | CapEx share | A stated share of capital expenditure for this activity. Never estimated. |
| | `opex_pct` ° | OpEx share | A stated share of operating expenditure for this activity. Never estimated. |
| technology | `process` new | Which process or technology | Which process the company uses, in the words of the report. |
| | `main_inputs` new | Main inputs it names | Which materials, parts or energy the report names as needed. |
| | `parts` new | Parts it makes itself | Which of the parts in the graph the company makes itself. |
| | `materials` new | Materials it names | Which of the materials in the graph the report names. |

The new ones, all with the sentence in front that the evidence fields of today have (`_EVIDENCE_PREFIX`), `required` false:

| Key | Name after "<activity>: " | Type, unit | ARP is told |
|---|---|---|---|
| `order_intake` | order intake | `currency_amount` | Orders won in the fiscal year for this activity, with currency and fiscal year in raw_value_text; company-wide totals do not count. |
| `revenue_change_pct` | change of revenue | `percentage`, % | The stated change of the revenue of this activity against the year before, negative when it fell. |
| `capacity_change_pct` | change of capacity | `percentage`, % | The stated change of the capacity for this activity against the year before, negative when it fell. |
| `volume` | volume produced or sold | `number` | The stated volume for this activity, with its unit and fiscal year in raw_value_text. |
| `volume_change_pct` | change of volume | `percentage`, % | The stated change of the volume against the year before, negative when it fell. |
| `margin_change` | change of margin, percentage points | `number` | The stated change of the margin of this activity, or of the segment that is mainly this activity, in percentage points. |
| `process` | process or technology used | `string` | Which process or technology the company uses for this activity, in the words of the report, separated by "; ". |
| `main_inputs` | main inputs it names | `string` | Which materials, parts or energy the report names as needed for this activity, separated by "; ". |
| `parts` | parts it makes itself | `string` | Which of these the company makes itself: <names>. Separated by "; ". |
| `materials` | materials it names | `string` | Which of these the report names for this activity: <names>. Separated by "; ". |

- `revenue_change_pct`, `capacity_change_pct` and `volume_change_pct` get `min_value` -100 and `max_value` 100000, so the built-in check of percentages accepts a fall and a rise above 100 %. `margin_change` has no limits.
- `parts` exists only for an activity whose products in the approved graph have a box of the kind `ProductTechnology` that leads to them with `COMPONENT_OF`; `<names>` are those boxes by name. `materials` the same with boxes of the kind `InputMaterial` and the relation `INPUT_TO`, `COMPONENT_OF` or `PROCESSED_INTO`. A product of an activity is a box it leads to with `PRODUCES`, `PROVIDES_SERVICE` or `USES_TECHNOLOGY`.
- For `process` the names of the boxes an activity leads to with `USES_TECHNOLOGY` are added: "For example: <names>."
- The fields of an activity keep today's order (four percentages, twelve evidence fields), then the ten new ones in the order of the table above that defines them. The groups exist only in the answer of `GET …/schema-draft`. So an existing schema keeps its content.
- `build_taxonomy_schema` without a choice gives the 16 of today; `approve_theme` passes the choice. The endpoint behind "New version from the theme" in the Workbench (`POST /api/taxonomies/{id}/versions/{v}/schema`) builds with the stored choice if there is one, keeps own values and "Other values", and answers 409 "The values come from a schema. Switch back to Theme Graph in Theme Lab first." while `source` is `schema`.
- Fields that belong to no activity (`kpis` of the theme, fields added in the Workbench whose id does not start with `<theme>_<activity>_`; the longest activity id that fits counts) form the group "Other values" at the end. They are on as long as they are in the schema.

**The choice** is stored in a `JsonDocumentRepo` namespace `theme_lab_schema`, key `builder_key`, once for each version of the schema (`versions`: number → choice), with a `choice_version` that goes up with every change:

| Field | Meaning |
|---|---|
| `all` | key → on or off, for all activities; a key that is missing is off |
| `activities` | activity id → key → on or off; only keys that were set for this activity |
| `parked` | field id → the field as it was when it was switched off |
| `source` | `graph` (default) or `schema` |
| `copied_from` | `schema_id`, `version`, `name` of the schema the values were taken from; null with `graph` |

- A value of an activity is on if `activities` says so, else as `all` says.
- **The newest schema is always right about what is on.** If someone added or removed a value in the Workbench, the choice of that activity is corrected first, as its own setting, for `GET` and before every `PUT`. `GET` never stores anything. A value deleted there comes back as generated.
- A version of the schema without its own choice takes that of the next lower version that has one, corrected by its fields as above. Only if no version of the schema has a choice, it is read from the fields: a key is on for all if at least one activity has its field, and an activity that differs has the difference in `activities`.
- A new version of a theme starts from the newest released schema of the version before: with its choice, its rules and settings of fields, its own values and "Other values", for the activities both have; `all` counts for the new ones, and `source` `schema` is taken over too. A field whose content differs from a released one gets the next free field version, as in `save_draft`, so the approval of the theme does not stop at it. Without a stored choice it starts with "Recommended".

**After the approval of the theme.** `approve_theme` saves the schema as version 1 and does not release it: with "Recommended", or for a new version of a theme with the choice of the version before. The words of the graph go in as today.

| Schema of the theme | Start of a run, "Send to project" |
|---|---|
| none (approved before themes got one) | built with the 16 of today and released, as today |
| a released version | the newest released one, also while a newer draft exists |
| only drafts, and no version of the schema has a stored choice (from the catalogue or from before this change) | that draft is released, as today |
| only drafts, and one has a stored choice | 409 "The schema is not approved yet. Open it on the Theme Machine and approve it." |

`POST …/schema` ("Build the schema") stays for the first two and the third line, and answers the same 409 in the last. `ThemeState` gets `schema`: `approved_version`, `approved_by`, `approved_at` (null without one), `draft_version` (null without a newer draft; a newest draft with the same content as the released version is none). `next_step` stays `machine` while there is only a draft with a stored choice; `next_text` is "The schema is not approved yet." A theme without any schema goes on as today.

**Reading and changing.** Role to read: every user. To change: analyst.

`GET …/schema-draft` answers `schema` (the newest version, draft or released; the released one if a newer draft has the same content), `choice_version`, `approved` (the newest released version or null), `source`, `copied_from`, `preset` (`recommended`, `today`, `all`, `none`, or null if `all` fits none of them) and `groups`: per group its `id`, `name`, `question`, `for_all` (key, name, on, `differs`: how many activities say otherwise) and `activities` (activity id, name, and per value `field_id`, `key`, `name`, `type`, `meaning`, `on`, `changed_here`, `only_here`, `rules`: how many rules name it). `name` and `meaning` are those of the table; for a field that is not in the table its name and description. `own` lists the values added by hand per activity, `other` the "Other values". With `source` `schema` there is one group `copied`, "Values of <name>". 409 "The theme is not approved yet." for a draft theme, 404 if the theme has no schema.

`PUT …/schema-draft` with `base` (the newest schema as the page read it, as the Workbench sends it), `choice_version` and exactly one of these, else 422 "Send one change at a time.":

| Body | Does |
|---|---|
| `preset` | sets `all` to the preset. What an activity has for itself stays |
| `all`: key → bool | sets these for all activities. An activity that has the key for itself keeps it |
| `activity`, `values`: key → bool | sets them for this activity. A key that then equals `all` is no longer its own |
| `activity`, `reset`: true | removes everything this activity has for itself |
| `source`: `schema`, `schema_id`, `version` | the draft holds only copies of the fields of this released schema, with ids `<theme>_copy_<id>`, their rules, checks, object types and default applicability; every id a field names gets the new form. All other fields are parked |
| `source`: `graph` | back to the values of the graph, with the choice as it was |

- The answer is that of `GET`. The draft is saved with `SchemaRegistry.save_draft`, so a released version is never changed and a draft no run has used keeps its number. Fields stay activity by activity in the order given under "The values", then the activity's own values, then "Other values" at the end.
- 409 "<schema> was changed since you opened it. Reload before saving." (the sentence of the register) if the content of the newest stored schema or `choice_version` is not that of the request. Only the content counts, not the number: with the same content the server gives `save_draft` the stored version as its base. The choice document is locked first, then the schema is saved, then the choice, in this order; so of two changes at the same time one gets the 409.
- With `source` `schema`, `preset`, `all`, `activity` and `reset` answer 409 "The values come from a schema. Switch back to Theme Graph first."
- For `source` `schema`: 404 "Schema not found", 422 "This version is not released.", 422 "Choose another schema." for the schema of the theme itself.
- 422 "A schema needs at least one value." if nothing would be on; nothing is stored then.
- 422 "Unknown value: <key>." and 422 "Unknown activity: <id>."
- A value that another value names cannot be switched off while the other stays on: 409 "“Electrolyser manufacturing: commercial-stage evidence” is used in a rule of “Electrolyser manufacturing: revenue amount”. Change that rule first." (the stored names). "Names" covers rules, checks, `computed_from`, `derived_rule` and `planned_field_id`. With several, the first in the order of the schema, also in a change for all.
- A parked field comes back as it was. A rule or check of it that names a value that is off by then is left out. If its `computed_from` or `derived_rule` names one, it stays off: 409 "“<name>” is worked out from “<other>”. Switch that on first."
- 422 "Platinum mining has no value “Parts it makes itself”." for `parts` or `materials` at an activity that cannot have them; in a change for all they are left out there.

**Own values** are added with the draft endpoint of the Workbench, id `<theme>_<activity>_own_<name>`, with `_2`, `_3` if it is taken. They can be switched with `activity` and `values` by their field id; presets, `all` and `reset` leave them alone.

**Approving** is the endpoint of the register: `POST /api/extraction/schemas/{id}/versions/{version}/release` with `expected`, role approver.

`POST …/schema-draft/discard` with `choice_version` (analyst) goes back to the newest released version with its own choice. A draft that no run or test has used is deleted, which `SchemaRegistry` cannot do yet; a used one stays in the history, and a next version with the released content follows, which counts as no draft. 409 "There is no approved version to go back to." without one.

**Search words.** `funnel_query` takes the names and words of the four percentage fields from the activity, not from the fields that are in the schema. The words of the graph are stored with the choice when the schema is built, and the caller passes them in, because `arp.research` may not import the theme graph. Words and search queries an analyst added to a field in the Workbench count as today, also while the field is parked; a graph word that was deleted from every field of the activity counts no more. All of it is frozen in the run as the schema is. A schema without a stored choice is searched exactly as today. New values, own values and copied fields add no words to the search. The revenue and R&D tiers ask the model only for fields that are in the schema; a metric whose field is off is `unresolved`, and no call is made for it.

## Slice 2: the window

The button in the head of the Theme Machine:

| State | Buttons |
|---|---|
| theme not approved | "Schema" as in `theme-lab-three-pages`, a preview |
| only a draft | "Draft Schema" in blue; "Next: Companies" outlined and off, with "Approve the schema first." |
| approved, no draft above it | "Edit Schema" outlined; "Next: Companies" in blue |
| approved and a draft above it | "Draft Schema" in blue; "Next: Companies" outlined and on. The line "Runs use version 1 until you approve this draft." |

**The window** covers the page as a dialog. Its head has "Draft Schema" (or "Schema, version 1"), the theme and "2 activities, 44 values". Then "Values come from" with "Theme Graph" / "A schema you have", and "View" with "Groups" / "Fields" / "Rules 3". Below: "Runs do not read these values yet." (decision 8). With "A schema you have" a list of the released schemas is there to pick one, with its number of values.

**Groups.** First "For all activities", on its own surface with a frame, that can be folded; folded it says what ARP asks: "Business activity 3 of 3, Early signals 6 of 8, Growth and orders 10 of 11, Technology and materials 4 of 4". It has the choice "Recommended" / "As today" / "All" / "None" and the four groups. Each group has its question, a box that switches the whole group ("3 of 3 on"; a dash if some are on), and its values with a switch and the meaning in one sentence. A value that an activity has another setting for says "1 activity differs". The box and the numbers here are about the settings for all, so a value an activity has for itself is not touched.
Below stands every activity with its name, what counts, and what ARP asks. A click opens it with the same four groups; one activity is open at a time. A value set here is marked "Changed here"; `parts` and `materials` are marked "Only for this activity". "Back to the settings for all" removes what this activity has for itself. "Other values" stands at the end if there are any.
"Add your own value" in an open activity has Name, Type and "What ARP should look for", and makes a field of this activity through the draft endpoint of the Workbench.

**Fields** is one table: On, Field, Type, "What ARP is told to look for", Rules, in sections by activity. A click on the row opens the field at the side with what counts, the exact instruction, search words, its rules and the settings of the Workbench's field editor. Every filled entry of the field is shown by its name; there is no JSON. A value that is off is in the table in grey, with its switch.

**Rules** is the list and the forms of the Workbench: Rule, Applies to, Checked ("While reading" / "After reading"), If it is broken, "Delete". The two built-in checks stand at the end: every answer has a quote, and percentages lie between 0 and 100. The form has one more choice "Applies to" with "All activities" and each activity. "All activities" adds the rule to every activity that has all its values, and says "Added to 3 of 4 activities. One lacks a value." "Suggest rules" stays as in the Workbench.

**Saving.** Every change is saved at once; the foot says "Draft saved." or the error, with "Try again". A failed switch goes back to where it was. On a 409 because someone else changed it, the window shows "Someone changed this schema. Load it again." with the button "Load again".

**Approving.** The foot has "Hold to approve schema" (`HoldButton`) for an approver; for an analyst "An approver has to approve this schema." After it the window shows a big check mark, "Schema version 2 is approved", who and when, how many activities and values, "Close" and "Next: Companies". A toast says the same if the window was closed meanwhile. "Back to version 1" asks "Discard this draft?" with "Discard" and "Keep it".

- A viewer sees everything and can change nothing: the switches are off for them and there is no foot.
- "Open in Schema Workbench" stays in the head of the window. What is changed there is in the window when it is opened again.
- On a phone the window fills the screen, the groups stand below each other, tables have their rows as blocks, and the foot stays in view.
- The focus stays in the window, Escape closes it, and it goes back to the button. Nothing is lost by closing.
- `.claude/skills/verify/features/README.md` is updated.

## Tests that change

- Tests that approve a theme and start a run, or read a released schema right after it, first approve the schema (`theme-knowledge-graph`, the five steps, `theme-company-reading`, `theme-lab-*`). Given, When and Then stay; the test-writer changes the helper that sets up a theme.
- Rows that say the approved theme has 16 values per activity in a released schema: now a draft with "Recommended". The builder lists each in the PR.
- `theme-lab-three-pages` AC-42: after "Approve theme" comes the approval of the schema, then "Next: Companies".

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-45, AC-46, AC-47
- Slice 2: AC-48, AC-49, AC-50, AC-51, AC-52, AC-53, AC-54, AC-55, AC-56, AC-57, AC-58, AC-59, AC-60, AC-61, AC-62, AC-63, AC-64, AC-65, AC-66

Until slice 2 is in, "Draft Schema" does not exist, so slice 1 brings one button to the Theme Machine: "Approve schema" beside "Schema" while there is only a draft. It is there for an approver only. Slice 2 replaces it and AC-29.

## Acceptance

**Fresh**: the theme "Electrolyser makers", version 1, just approved, with two approved activities: "Electrolyser manufacturing" (M) and "Platinum mining" (P). M leads with `PRODUCES` to the product "PEM water electrolyser". "Membrane" (`ProductTechnology`, `COMPONENT_OF`) and "Iridium" and "Platinum" (`InputMaterial`, `INPUT_TO`) lead to that product. P has no product. No run.
**Old**: a theme whose schema version 1 with the 16 values of today is released, as before this change, with one activity.

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Fresh | `GET …/schema-draft` | `schema.version` 1, not released, `approved` null, `preset` `recommended`, `source` `graph`; four groups in the order `business`, `early`, `growth`, `technology` | holdout |
| AC-2 | Fresh | the fields of its schema are counted | M has 23 (13 of the 16 of today, 10 new), P has 21 (without `parts` and `materials`); no field ends in `_opex_pct`, `_rd_pct` or `_rd_amount` | holdout |
| AC-3 | Fresh | the fields `parts` and `materials` of M are read | the instructions name "Membrane", and "Iridium" and "Platinum" | holdout |
| AC-4 | Old | `build_taxonomy_schema` runs with "As today" for its theme | the content equals the stored version 1, field by field | unit |
| AC-5 | Old | `GET …/schema-draft` | `approved.version` 1, `preset` `today`, no activity has a value for itself | holdout |
| AC-6 | Fresh | a run is started | 409 "The schema is not approved yet. Open it on the Theme Machine and approve it."; there is no run | holdout |
| AC-7 | Fresh, the schema approved with the endpoint of the register | a run is started | it starts with `schema_version` 1 | holdout |
| AC-8 | A theme approved before themes got a schema, without one | a run is started | the schema is built with 16 values per activity and released, the run starts | holdout |
| AC-9 | Fresh | `GET /api/theme-builder/themes`, before and after the approval of the schema | before: `next_step` `machine`, `next_text` "The schema is not approved yet.", `schema.approved_version` null, `draft_version` 1; after: `next_step` `companies`, `approved_version` 1, `draft_version` null, `approved_by` the approver | holdout |
| AC-10 | Fresh | `PUT` with `all` `{"backlog": false}` | no field ends in `_backlog`; the version is still 1; `for_all` of `backlog` is off | holdout |
| AC-11 | After AC-10 | `PUT` with `activity` M, `values` `{"backlog": true}` | M has the field, P has not; M shows `changed_here`; `differs` of `backlog` is 1 | holdout |
| AC-12 | After AC-11 | `PUT` with `all` `{"backlog": true}`, then `{"backlog": false}` | M still has the field after both, P only after the first; M shows `changed_here` both times, `differs` is 0 after the first and 1 after the second | holdout |
| AC-13 | After AC-11 | `PUT` with `activity` M, `reset` true | M has no field `backlog`, nothing of M is `changed_here` | holdout |
| AC-14 | Fresh, M has `backlog` for itself off | `PUT` with `preset` `all` | every key is on for all, M has no field `backlog`; `preset` is `all` | holdout |
| AC-15 | Fresh; in the Workbench the field `backlog` of M got the exclusion word "fuel cell" | it is switched off, then on | the field has the exclusion word again | holdout |
| AC-16 | Fresh, with the rule "revenue amount needs commercial-stage evidence" on M | `stage_commercial` is switched off for all | 409 "“Electrolyser manufacturing: commercial-stage evidence” is used in a rule of “Electrolyser manufacturing: revenue amount”. Change that rule first."; nothing has changed | holdout |
| AC-17 | Fresh | `PUT` with `preset` `none` | 422 "A schema needs at least one value."; the schema is as before | holdout |
| AC-18 | Fresh | `PUT` with the key `nonsense`; with the activity `nobody` | 422 "Unknown value: nonsense."; 422 "Unknown activity: nobody." | holdout |
| AC-19 | Fresh; the draft was changed in the Workbench after it was read | `PUT` with the old `base` | 409 with the sentence of the register; the change of the Workbench is still there | holdout |
| AC-20 | Old | `PUT` with `all` `{"order_intake": true}` | version 2 is a draft with the field, version 1 is unchanged and released; a run started now uses version 1 | holdout |
| AC-21 | After AC-20 | `POST …/schema-draft/discard` | `schema.version` is 1, `order_intake` is off, `draft_version` null | holdout |
| AC-22 | Fresh | `POST …/schema-draft/discard` | 409 "There is no approved version to go back to." | holdout |
| AC-23 | Fresh; a released schema "Key financials" with 7 fields, one of them with a range rule | `PUT` with `source` `schema` and it, then `source` `graph` | first the schema has 7 fields with ids `<theme>_copy_…`, the rule among them, `copied_from.name` "Key financials"; then the fields of before | holdout |
| AC-24 | A theme with an own field added in the Workbench that belongs to no activity | `GET …/schema-draft`, then `PUT` with `preset` `today` | it is in the group "Other values", before and after | holdout |
| AC-25 | Runs over the same stored English reports: with "Recommended", with only `process` on, with every value of M off, with `source` `schema` | the companies the search finds are compared | they are the same, with the same search words for each activity | holdout |
| AC-26 | A schema without `revenue_pct` and `rd_pct`; the revenue and R&D tiers on | a company is read | no model call asks for them, both are `unresolved`, the company does not fail | unit |
| AC-27 | A viewer; an analyst | `PUT …/schema-draft` as viewer; the release as analyst | both 403 | holdout |
| AC-28 | Any order of switching for all, for one activity, reset, preset, Workbench edit, approve and discard | after each step the schema is compared with the choice | exactly the values that are on are in the newest version, and no released version has changed | unit |
| AC-29 | Fresh, slice 1 only, as approver; as analyst | "Approve schema" on the Theme Machine is clicked, the page reloaded | the button is gone and the way to Companies is open; the analyst does not see the button | holdout |
| AC-30 | Fresh; `backlog` of M was deleted in the Workbench | `GET …/schema-draft`, then `PUT` with `all` `{"volume": false}` | `backlog` is off at M, `changed_here`, `differs` 1; after the `PUT` it is still off | holdout |
| AC-31 | After AC-11 the schema is approved, then `volume` is switched off for all | the draft is discarded | `backlog` is off for all and on at M as at the approval, `volume` is on | holdout |
| AC-32 | After the first `PUT` of AC-12 (on for all, and on at M for itself) | two `PUT` with the same `base` and `choice_version`: `reset` of M, which leaves the schema as it is, then `all` `{"backlog": false}` | the second gets the 409; M has nothing for itself, `backlog` is on at both | holdout |
| AC-33 | The three change fields | the built-in checks see 150, -40 and -120 | 150 and -40 pass, -120 fails | unit |
| AC-34 | A theme from the catalogue whose schema is a draft from before this change | a run is started | the draft is released and the run starts | holdout |
| AC-35 | After AC-10 | "New version from the theme" is used in the Workbench | the schema still has no field `backlog`, and has `parts` and `materials` of M | holdout |
| AC-36 | Old | `PUT` with `preset` `today` | version 1 stays the newest, `draft_version` null | holdout |
| AC-37 | `source` is `schema` | `PUT` with `preset`; `PUT` with `source` `schema` and an unknown schema, a draft version, the schema of the theme | 409, 404, 422, 422 with their sentences | holdout |
| AC-38 | Fresh, with the rule of AC-16 | both values are switched off for all in one change, then only `revenue_amount` is switched on | both changes are stored; `revenue_amount` is back without the rule | holdout |
| AC-39 | Fresh; an own value "Backlog" is added to M, and `milestone` of M is set for itself (off, then all of `early` off, then on at M) | `PUT` with `preset` `none` | the schema holds `milestone` of M and the own value, not the field `…_backlog` | holdout |
| AC-40 | After AC-20, version 2 was tested in the Workbench | the draft is discarded | `draft_version` null, `schema.version` 1, `next_step` as before AC-20 | holdout |
| AC-41 | A theme that is a draft; a theme without a schema | `GET` and `PUT …/schema-draft` | 409 "The theme is not approved yet."; 404 | holdout |
| AC-42 | Fresh | `PUT` with `preset` and `all` together; `PUT` with `parts` on at P | 422 "Send one change at a time."; 422 "Platinum mining has no value “Parts it makes itself”." | holdout |
| AC-43 | Fresh | `POST …/schema`; "Send to project" of a theme whose only schema is a draft with a choice | both 409 "The schema is not approved yet. Open it on the Theme Machine and approve it." | holdout |
| AC-44 | After AC-11, with a rule and an own value of M, approved; a field of M was changed and approved again; version 2 of the theme is made with one more activity and approved | `GET …/schema-draft` of version 2 | `backlog` is on at M and off at P and at the new activity; the rule and the own value are there; the approval of the theme went through | holdout |
| AC-45 | Fresh; version 1 was tested in the Workbench and then edited there, so version 2 is a draft | a run is started | 409 "The schema is not approved yet. Open it on the Theme Machine and approve it."; version 2 is not released | holdout |
| AC-46 | Old | `order_intake` is switched on, off and on again, each time with the last answer as `base` | all three are stored; the field is in the newest draft | holdout |
| AC-47 | Old, whose fields have no words from the graph | the search words of a run are compared with those of before this change | they are the same | unit |
| AC-48 | Fresh, as approver | the Theme Machine is open | "Draft Schema" is there; "Next: Companies" is off and says why; no table of the schema is on the page | holdout |
| AC-49 | Journey: Fresh, as approver | "Draft Schema" is clicked, "Orders / backlog" is switched off for all, "Hold to approve schema" is held, "Next: Companies" is clicked, then the Theme Machine is opened and reloaded | the window said "Schema version 1 is approved" with the person and the time; Companies opened; "Edit Schema" is there, and in it "Orders / backlog" is off | holdout |
| AC-50 | Fresh | the window opens | the four groups stand under "For all activities" with their question, each value has a switch and a sentence that says what it means; both activities are listed below | holdout |
| AC-51 | The window, P open | one value is switched off at P, then "Back to the settings for all" is clicked | first "Changed here" at the value and "1 activity differs" at the same value above; then neither | holdout |
| AC-52 | The window, M open | the window is looked through | "Only for this activity" stands at "Parts it makes itself" and "Materials it names", and nowhere at P | holdout |
| AC-53 | The window | the box of the group "Early signals" is clicked with some values on, then again | first all 8 are on, then none; the box says "8 of 8 on", then "0 of 8 on"; P, which has one of them for itself, keeps it | holdout |
| AC-54 | The window | "For all activities" is folded | it says for each group how many values are on; the choice stays | holdout |
| AC-55 | The window, view "Fields" | the row of a value is clicked | the side shows the exact instruction, the search words, the rules and every other filled entry by its name, equal to the stored field; no JSON | holdout |
| AC-56 | The window, view "Rules" | a rule "Revenue amount needs On the market" is added for "All activities", then one between "Materials it names" and "Main inputs it names" | the first is in both activities; the second says "Added to 1 of 2 activities. One lacks a value." | holdout |
| AC-57 | The window, M open | "Add your own value" is filled with "Service contracts", Amount and a sentence | it stands at M with "Yours", is a field of M in the schema with the id `…_own_service_contracts`, and is in the Schema Workbench | holdout |
| AC-58 | The window; the server answers a switch with an error | the switch is clicked | it goes back, the foot shows the error with "Try again"; "Draft saved." is not there | holdout |
| AC-59 | The window; the schema was changed elsewhere | a value is switched | "Someone changed this schema. Load it again."; after "Load again" the other change is there | holdout |
| AC-60 | Old after AC-20, as approver | the Theme Machine is open, then "Back to version 1" and "Discard" are clicked in the window | first "Runs use version 1 until you approve this draft."; then "Edit Schema" and no draft | holdout |
| AC-61 | The window as analyst; as viewer | it is open | the analyst can switch and reads "An approver has to approve this schema."; the viewer cannot switch and has no foot | holdout |
| AC-62 | The window | "A schema you have" is chosen and "Key financials" picked | the view lists its 7 values, "Theme Graph" brings the groups back | holdout |
| AC-63 | The window, used with the keyboard alone | it is opened, a value switched, a view changed, the window closed with Escape | every control can be reached and its focus seen; the focus is back at "Draft Schema" | holdout |
| AC-64 | The window with 1 and with 12 activities | it is open at 390, 1024 and 1440 px, in dark and light | nothing scrolls sideways, the foot stays in view, amber is only what waits for a person; a group that is partly on can be told from one that is on without colour | evaluator |
| AC-65 | The window | its texts are read by someone who has not seen Theme Lab | it is clear what "For all activities", "Changed here" and "Approve" do, and that runs do not read the values yet | evaluator |
| AC-66 | A theme that is not approved | "Schema" is clicked | the preview of today, no switch, no foot | holdout |

Must not change: a released version of a schema (AC-28); which companies a search finds (AC-25); themes with a schema from before this change start runs without a new approval (AC-20, AC-34) and are searched as before (AC-47).
