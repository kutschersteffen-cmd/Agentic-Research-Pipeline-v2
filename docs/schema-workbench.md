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

## From draft to run

1. In the taxonomy library open the ratified version, follow **Open in Schema Workbench**, edit a field and save it. A change to a released version makes the next draft version. A save made from an older version is refused with a conflict message.
2. **Test** runs that exact version on a few companies and shows every answer with its page and every rule that was broken. An approver can then **Release** the version; the released version stays available in Theme Builder while the next one is edited.
3. A theme run stores the exact schema version it started with. With the funnel on, the funnel takes its search terms and field names from that version's activity fields; with the funnel off, evidence search keeps the activity's seed keywords.
4. Save companies from the results as a universe and send them to Argus with **Argus →**. Argus starts with the schema version of the source run.
5. The run stores the exact schema version it used.
