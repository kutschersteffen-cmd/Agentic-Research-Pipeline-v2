# Theme Lab: the Extraction Profile, in a window after the schema

Status: Approved on 2026-12-31 by the project's coordinator, on the owner's order of 00:13 and 00:15 and the owner's standing word that recommended options may be taken; the owner can still change it
Slug: `theme-lab-extraction-profile`
Risk: `risk:normal`. No table, no Alembic revision, no new dependency. No change under `arp/extraction`, `arp/llm`, `arp/golden_set` or in `arp/config.py`.
Size: `S`, two slices, one PR each: 1 the profile of a theme and its use (backend), 2 the window. Each PR says `Spec: theme-lab-extraction-profile` and has a line `Rows:` with its ids from "Slices".
Order: slice 1 after slice 1 of `theme-lab-values` and slice 1 of `theme-lab-schema-rules` (with the 29 values); slice 2 after slice 2 of `theme-lab-draft-schema` and the shared form of the profile (thread of the new Argus extraction).

## Summary

The owner on 2026-12-31: "Extraction Profile muss dann alle anderen einstellungen beinhalten die nicht direkt im schema definiert sind, und muss dann auch im theme lab erreichbar sein." (00:13) and "vllt könnte man die Schema screen vereinheitlichen und in Theme lab im modul darstellen, genauso wie das extraction profile danach im modul dargestellt wird." (00:15).

The schema says what is looked for and which rules hold. The Extraction Profile says how it is read: quality, PDF reader, search, models, passages or pages, how many values per call, from when a person has to look. After this change a theme uses the same profiles as Argus. On the Theme Machine the schema opens in its window as before, and after it the Extraction Profile in the same kind of window.

## Decisions

1. **One set of profiles** for Argus and Theme Lab: the ones of `/api/argus/profiles`, with the same form. A profile changed in Argus counts in Theme Lab too, from the next reading.
2. **The profile is for reading the values of the schema.** Finding companies keeps its own settings on the page Search (pages, models, whole report), because it decides who is in the theme.
3. **A theme picks a profile and may differ from it**, as a flow in Argus does. Without a choice it uses the default profile, so nobody has to open the window.
4. **Order on the Theme Machine:** Theme Graph, schema, Extraction Profile, then "Next: Companies". The profile needs no approval.

## Non-goals

- New settings of the profile, and which there are: thread of the new Argus extraction. A setting it adds is in Theme Lab without a change here.
- Editing the check rules in the profile. In Theme Lab they are in the schema only.
- Moving the settings of the search into the profile.

## Slice 1: the profile of a theme

- **Stored** per theme in the `JsonDocumentRepo` namespace `theme_lab_values`, key `profile:<taxonomy_id>`, for all versions: `profile` (a name) and `overrides` (`ProfileOverrides`). Nothing stored means the default profile without a difference.
- **Values per call.** A profile whose `batch_size` is 0 or 1 reads one value per call, which is dear with 29 values for an activity. So Theme Lab lets eight share a call unless a person set another number for this theme (also 0), and `settings` shows 8. For the form and the label the profile counts with these eight, so a 0 that a person sets is stored as a difference and the label says "(changed)". A profile with the reading "checked" of Argus has its own numbers (`read_together`, `fields_per_call`); the exception does not apply to it.
- **`GET …/extraction-profile`**, every user: `profile`, `overrides`, `settings` (what counts now, as `resolve` gives it), `label` ("Quick (changed)"), `app` (the app's value for each key that is empty), `last_run` (label of the newest reading; null without one). If the stored profile was deleted, or was changed in Argus so that it no longer fits the difference of the theme, the default profile counts without a difference; `missing_profile` (the old name) or `problem` (the sentence of Argus) says why. A reading always starts. The next `PUT` clears it.
- **`PUT …/extraction-profile`**, role analyst, with `profile` and `overrides`: 404 "There is no profile \"<name>\"."; 422 with the sentences of Argus for settings that do not fit together. While values are read it is stored and counts from the next reading.
- **Reading the values** (`theme-lab-values`) uses it: the app's settings, then those of the quality (`MODES[mode]`), then `step_overrides`. That replaces the models of the run and the fixed eight values per call. The registry and the search index of this reading are built with these settings, so the PDF reader and the search count; the filter for stale filings and the cut-off stay. Each row keeps the label, the settings and `send_below_score` of its reading, and `doubtful` is judged by that one, so a changed profile changes no row. The cost limit is what is left of the theme run's, at most `cost_limit_usd` of the profile; a reading started by hand takes the one entered, with that of the profile as the start value. 
- The run stores `settings` (with `mode`), `settings_profile` and the cost limit that counted as a run of Argus does (`run_params`), so a later change of the profile does not change what a run says about itself. "Continue" goes on with the stored ones.
- Another profile does not make a value missing. `POST …/values/run` gets `again` (default false): with it all values of the companies are read again, also those that are not missing. Until a company is read again its old rows count; "Continue" reads the rest. A value read again is open again, as after a new report. `GET …/values` gets `profiles` (the labels of its rows), `profile_changed` (the settings of now differ from those of a row) and `old_rows` (companies that a stopped `again` has not reached).
- `GET …/companies` takes `value_calls_per_activity` from one function beside the profiles in Argus, which knows every way of reading, the "checked" one too.
- `arp.domains.rd_lab` reaches the profiles through `arp.domains.argus.public`.

## Slice 2: the window

- **Theme Machine.** Under the schema stands "Extraction Profile" with its label and one line: "Standard. Normal quality, up to 8 values per call, a person looks below 60 %." (the numbers from `settings`) and the button "Extraction Profile". The check mark window after approving a schema has "Next: Extraction Profile" as the first button, then "Next: Companies".
- **The window** has the frame, the head, the foot and the keyboard behaviour of "Draft Schema". In it is the shared form of the profile (`ProfileFields` of Argus) with, around it: the choice of the profile, its settings, what is changed for this theme, "Save as template". Speed, "Make default" and "Delete" are left out, and before a profile is replaced it says "This changes it for Argus and all themes." Under the cost limit stands "At most what is left of the limit of the run." Its foot says "Saved." or the error, and has "Back to schema" and "Next: Companies".
- What differs from the profile is marked "Changed for this theme", with "Back to the profile".
- **Search** has in stage 4, under "Read the values of the schema", the line "Extraction Profile: Standard" with "Change", which opens the same window over the page. The dialog "Start run" names it. The choice of models further up says "For finding companies."
- **Values** says under its head "Read with Standard on 31 Dec 2026", or "Read with 2 profiles". If the settings differ by now: "The profile has changed since." with "Read all again", which asks first: "The values of 96 companies are read again. That costs about as much as the last reading: 1.20 USD. 38 decisions on values are lost and have to be made again." After a stop: "55 of 96 companies still have the values from before."
- A viewer sees all settings and changes none. A deleted profile: "The profile \"Quick\" was deleted. Standard counts now."

## Tests that change

- The unit row of `theme-lab-values` that "Highest quality" also reads the values changes to: the models of the profile read them.
- The window after approving the schema has "Next: Extraction Profile" first; "Next: Companies" stays, so the row of `theme-lab-draft-schema` about it still holds.

## Slices

- Slice 1: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17
- Slice 2: AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24

Must not change: the profiles of Argus and their page; the settings and the cost of finding companies; a theme without a stored choice where the default profile is the standard one.

## Acceptance

Fixtures "Values" and "Read" as in `theme-lab-values`. The profile "Quick" exists beside "Standard".

| ID | Given | When | Then | Checked by |
|---|---|---|---|---|
| AC-1 | Values, nothing chosen | `GET …/extraction-profile` | the default profile, `overrides` empty, `label` is its name | holdout |
| AC-2 | Values | `PUT …/extraction-profile` with "Quick" and `send_below_score` 0.9; a second user asks | both get "Quick (changed)" and 0.9 in `settings`; the profile "Quick" itself is unchanged | holdout |
| AC-3 | Values with "Quick", which has the quality `cheap` and no model of its own | the values are read | the calls use the models of `cheap`; the run says `settings_profile` "Quick" | holdout |
| AC-4 | Values, nothing chosen; then `batch_size` 12 for this theme | the values of a company that is only in M are read | 4 reading calls, then 3 | unit |
| AC-5 | Values, nothing chosen | `PUT …/extraction-profile` with `batch_size` 0 | `settings` shows 0, `label` is "Standard (changed)", and each value is read in its own call | unit |
| AC-6 | The profile has the PDF reader "text" | the values are read | the documents were read with "text"; finding companies uses the reader of the app | unit |
| AC-7 | Read; `send_below_score` is changed from 0.6 to 0.9 without a reading | `GET …/values` | every status is as before; `profile_changed` is true | holdout |
| AC-8 | `again`, stopped after 1 of 4 companies | `GET …/values`, then `POST …/values/continue` | `old_rows` 3 and their old rows; then all are new | holdout |
| AC-9 | The theme has a model of its own for reading; "Quick" gets the same one for checking in Argus | `GET …/extraction-profile`, then a reading | 200 with `problem`; it reads with the default profile | unit |
| AC-10 | A value with quote, no failed check and confidence 0.85 | `GET …/values` after a reading with `send_below_score` 0.7, and one with 0.9 | `clear`, then `doubtful` | holdout |
| AC-11 | A theme run with 5 USD that cost 3; the profile has a cost limit of 1 | the values are read | the limit of the reading is 1 USD | unit |
| AC-12 | A stopped reading; the profile is changed | `POST …/values/continue` | it goes on with the settings it started with | unit |
| AC-13 | Read; another profile is chosen | `GET …/values`, then `POST …/values/run`, then the same with `again` true | `missing` 0; 409 "Every value is read."; all values of A, B, C and D are read again | holdout |
| AC-14 | "Quick" is chosen, then deleted in Argus | `GET …/extraction-profile` | the default profile counts, `missing_profile` is "Quick" | holdout |
| AC-15 | Values | `PUT …/extraction-profile` with a profile that does not exist; with search by words and a reranker | 404; 422 with the sentence of Argus; nothing is stored | holdout |
| AC-16 | A viewer | `PUT …/extraction-profile` | 403; `GET` works | unit |
| AC-17 | Another profile is chosen | a theme run is started with the switch for values off | calls, models and cost are those of before | holdout |
| AC-18 | The Theme Machine with an approved schema | "Extraction Profile" is clicked, "Quick" chosen and the page reloaded | the line on the page names "Quick" | holdout |
| AC-19 | The window | one setting is changed, then "Back to the profile" is clicked | first "Changed for this theme" stands at it, then not | holdout |
| AC-20 | An approver approves the schema in its window | "Next: Extraction Profile", then "Back to schema", then again and "Next: Companies" are clicked | each window follows the other without a reload; at the end Companies is open | holdout |
| AC-21 | The tab Search | "Change" at the Extraction Profile is clicked and the window closed | the page is where it was, with the new name | holdout |
| AC-22 | Read; another profile is chosen | the tab Values is open and "Read all again" confirmed | the question names the number of companies and the last cost; then a reading runs | holdout |
| AC-23 | A viewer | the window is open | every setting is shown, none can be changed | holdout |
| AC-24 | Both windows at 390, 1024 and 1440 px, dark and light, by mouse and by keyboard alone | they are used one after the other | they look and behave as one flow; nothing scrolls sideways; the focus goes back to the button | evaluator |
