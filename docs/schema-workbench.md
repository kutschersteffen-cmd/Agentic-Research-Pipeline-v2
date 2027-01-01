# Schema Workbench

The Schema Workbench edits the field definitions that R&D Lab and Argus use. For a ratified taxonomy, ARP generates the starting fields per activity. Every schema is written, tested and released in one place: Design Studio, **Schema Workbench** (`#/transition/workbench`). The taxonomy library and Argus link to it.

## Defining a field

| Setting | Purpose |
|---|---|
| Meaning, data type, unit | What value is meant and how it is shown. |
| Extraction instructions, search terms | What counts as evidence, and the wording that points to the field in reports. |
| Document types, sections, fallback | Where Argus looks first, and whether it may widen the search when a preferred source is missing. |
| Checks and evidence | Values and quotes pass the existing type, plausibility and source checks. |
| More settings (closed until opened) | The order of the document types, XBRL tags, the sectors, countries and regimes a field applies to, the limits from which a value is sent to review, high risk, and a yes or no made from other fields without the model. |

With an order, only the first document type a company has is read; without one, all of them are. A schema drafted from a document keeps a link to that file. The search above the list also finds a schema by its technical id.

How to word a field, with the rules learned from measured reading errors: [`schema-design`](../.claude/skills/schema-design/SKILL.md).

## Rules

Every rule applies during or after extraction. Four kinds are filled in as a form; the tab **Formula** takes one line of text, for example `about([Total emissions], [Scope 1] + [Scope 2] + [Scope 3], 2 %)`.

- Typing `[` lists the fields. **What a formula can do** lists the functions, among them last year's value, the sum of the parts that were found, all rows of a field and a trend over years.
- A formula can also come from a sentence (**Write the formula**, one or two model calls) or from one of 15 ready-made rules. ARP says in words what the formula means before it is added.
- A missing value never counts as kept or broken: the result is **Not checked** with the reason. Units are compared too, so EUR never meets tCO2e.
- `answer("Is the coal exit a firm commitment?")` asks the company's report a yes or no question, one model call each time the answer decides the rule. ARP takes only an answer with a quote that stands word for word in the report and has at least two words; otherwise the rule says “Not checked”. Such a rule applies after extraction, and holds at most three questions. **Rules in this test** and Review show question, answer, quote and page.
- **Try it** checks examples. A version can be released once every formula has a fitting example that is kept and one that is broken.
- A broken rule sends the value to Review, or only leaves a note at it. The value itself never changes.

## From draft to run

1. In the taxonomy library open the ratified version, follow **Open in Schema Workbench**, edit a field and save it. A change to a released version makes the next draft version. A save made from an older version is refused with a conflict message.
2. **Test** runs that exact version on a few companies and shows every answer with its page and every rule that was broken. An approver can then **Release** the version; the released version stays available in Theme Builder while the next one is edited.
3. A theme run stores the exact schema version it started with. With the funnel on, the funnel takes its search terms and field names from that version's activity fields; with the funnel off, evidence search keeps the activity's seed keywords.
4. Save companies from the results as a universe and send them to Argus with **Argus →**. Argus starts with the schema version of the source run.
5. The run stores the exact schema version it used.
