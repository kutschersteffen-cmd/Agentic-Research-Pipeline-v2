# Agentic Research Pipeline

Research runs extract values about companies from documents and data sources; people review them, and the accepted values become the facts that get published.

## Language

### Workspaces

**Argus View**:
The workspace that extracts cited data points from disclosures and scores them (before 2026-12-12: Argus). Route `#/argus`. "Argus" alone still names the extraction engine and its runs.
_Avoid_: Argus (for the workspace)

**Theme Lab**:
The workspace that researches themes and finds the companies exposed to them (before 2026-12-12: R&D Lab). Route `#/rdLab`; the backend domain stays `rd_lab`.
_Avoid_: R&D Lab

**Design Studio**:
The workspace that was Transition Intelligence Platform / Transition Intel. Route `#/transitionIntel`; the backend domain stays `transition`. Its scope: (1) portfolio monitoring and analytics, such as financed emissions at portfolio level, and universe screening for engagement; (2) the Schema Workbench; (3) transition plan assessment and barriers, including mapping barriers against plan actions to assess feasibility; (4) the rules engine and scoring engine. Only what already exists is in the app today; the rest needs a spec.
_Avoid_: Transition Intel, Transition Intelligence Platform

**StewardIQ** and **Data Hub** keep their names.

The API and stored data keep the old workspace values (`Argus`, `R&D Lab`, `Transition` on schema rows); only the screens show the new names.

### Runs

**Run**:
One execution of a pipeline over its inputs, usually a list of companies, with a status, progress counts and the results it produced.
_Avoid_: batch. A run is not a job: a **job** is the unit of background work that executes a run (or another task).

**Run type**:
Which pipeline a run executes: extraction, financials, theme, xbrl_fetch and so on.

**Resume**:
Continuing a run that crashed, failed, was cancelled or did not reach every company, from what its creator stored; companies already done or stopped for review are not run again.
_Avoid_: retry, restart, re-run

**Job**:
One row of the `jobs` table: a unit of background work written by the API and claimed and run by `arp worker run`. Work that outlives a request is a job; at most one active job per run.
_Avoid_: task, thread

**Lease**:
The claim that one worker holds on a job while it runs (`jobs.lease_owner`, renewed by a heartbeat); after it expires another worker takes the job over. A second worker on the same run is refused because only one job per run is active.
_Avoid_: lock (that is the short read-modify-write on a run's record)

**Company**:
One row of `companies`, with its identifiers (ISIN, CIK, ticker, ...) in `company_identifiers`. `CompanyRef` is the small reference passed between packages. Merging two companies keeps one and re-points everything that referred to the other.

**Filing register**:
The official place where the listed companies of a country must file their reports (France: AMF, via info-financiere.gouv.fr). The document search asks the one of the country in a company's ISIN (`arp/discovery/registers/`). It is not the identity register, which holds company identifiers.
_Avoid_: register (alone), national database

**Document chunk**:
A passage of a parsed document stored in `document_chunks` (the document's sections are in `document_sections`); what retrieval searches and what a citation points back to.

### From run to fact

**Observation**:
One value a run or source reports for a company, field, period and basis, with its citations.
_Avoid_: datapoint, extracted value

**Review item**:
A question queued for a person about one observation, or about a whole record.
_Avoid_: queue entry, task

**Whole-record item**:
A review item about a company's entire result in a run rather than one value; its decision covers every observation of that result routed to review.

**Decision**:
A reviewer's answer to a review item: approve, edit, correct, reject, escalate or hold.
_Avoid_: verdict, ruling

**Item state**:
Where a review item stands: pending, first done, second done, disagreed or final. Only a final item changes facts.

**Fact**:
The current accepted value for a company, field, period and basis, kept as a history of versions.
_Avoid_: current value, golden record

**Fact ledger**:
The rules that turn a run's observations, review items, decisions and cosigns into item states and fact versions.
_Avoid_: fact engine, review applier

### Themes

**Theme graph**:
The nodes, edges and knowledge entries of one taxonomy version. Draft while the taxonomy version is draft, read-only once it is ratified.
_Avoid_: theme map, theme network

**Node kind**:
What a theme graph node is: Theme, SubTheme, BusinessActivity, ProductTechnology, InputMaterial or Application.

**Distance**:
The least total weight from a node to the theme node over the returned edges outside the negative family; HAS_SUBTHEME weighs 0, every other relation 1.
_Avoid_: relevance, score

**Specificity**:
A band on an edge (dedicated, specialised, multi-use, generic) that says how tightly the link ties to the theme; kept apart from distance.

**Pathway**:
The path from an activity a run included for a company to the theme.
