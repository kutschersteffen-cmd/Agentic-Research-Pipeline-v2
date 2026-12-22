import type { FieldDefinition, FlowFile, FlowRow, PriorRun, RepeatRow, RunManifest } from "../types";

// An Argus flow (#/argus/<flow_id>/<step>): step 1's text, as the spec writes it.

export const flowHref = (flowId: string, step: number) => `#/argus/${flowId}/${step}`;
export const checkHref = (flowId: string) => `#/argus/${flowId}/check`;

/** The setup steps (spec research-workbench, slice 5): 1 Companies, 3 Extraction Profile (the schema and the settings), then Check. */
export type SetupStep = 1 | 3 | "check";

/** Where a step's address stands in the three setup steps (the list pane's stepper): 0, 1 or 2. */
export const flowStepOf = (param: string | undefined): number => (param === "3" ? 1 : param === "check" ? 2 : 0);

/** The Review screen of a run, on one item when given. */
export const reviewHref = (runId: string, item?: string) => `#/argus/review/${encodeURIComponent(runId)}${item ? `/${encodeURIComponent(item)}` : ""}`;

/** What `#/argus/<flow_id>/<param>[/<item>]` shows: a setup step, or (for the retired steps 4 and 5) where the flow's run is now. */
export function setupTarget(
  param: string | undefined, flow: { flow_id: string; run_id?: string | null; step?: number }, item?: string,
): { step: SetupStep } | { to: string } {
  // The address alone, the old Settings and Documents steps (their content is in step 1 and the panel now) open step 1.
  if (param === undefined || param === "settings" || param === "2") return { to: flowHref(flow.flow_id, 1) };
  if (param === "1" || param === "3") return { step: Number(param) as SetupStep };
  if (param === "check") return { step: "check" };
  const run = flow.run_id ? encodeURIComponent(flow.run_id) : null;
  if (param === "4") return { to: run ? `#/argus/run/${run}` : checkHref(flow.flow_id) };
  if (param === "5" || param === "review") return { to: flow.run_id ? reviewHref(flow.run_id, item) : flowHref(flow.flow_id, 3) };
  return { to: flowHref(flow.flow_id, (flow.step ?? 1) >= 3 ? 3 : 1) }; // a step that does not exist: the furthest one reached
}

export const extractedBeforeText = (p: PriorRun | null) =>
  p ? `${p.label} · ${p.date} · ${p.approved} approved · ${p.waiting} waiting` : "Never";

export const documentsText = (count: number, types: string[]) => (count ? `${count} (${types.join(", ")})` : "None");

/** Step 1's MATCHED cell: the server's problem for the row, or that one issuer matched. */
export const matchedText = (problem: string | null) => (problem ? `● ${problem}` : "✓ one issuer");

/** Step 2's HOW IT WILL BE READ cell: pages with almost no text need OCR; `—` when the file has no parsed pages. */
export const readingText = (f: { pages?: number | null; scanned_pages?: number | null }) =>
  f.pages == null ? "—" : f.scanned_pages ? `scanned, ${f.scanned_pages} ${f.scanned_pages === 1 ? "page needs" : "pages need"} OCR` : "born-digital";

export const continueLabel = (n: number) => `Continue with ${n} ${n === 1 ? "company" : "companies"}`;

/** What was typed into a company form, without the fields left empty. */
export const typedCompany = <T extends { name: string }>(form: T) =>
  Object.fromEntries(Object.entries(form).filter(([, v]) => String(v).trim())) as { name: string } & Partial<T>;

/** The step a flow URL names: 1 when it names none, null when it names something that is not step 1 to 5. */
export const stepFromUrl = (param: string | undefined): number | null =>
  param === undefined ? 1 : /^[1-5]$/.test(param) ? Number(param) : null;

/** Step 1: rows can be edited and removed until the flow has a run or a Start is being dispatched.
 * A `starting` flag older than a minute is left over from a Start that died, as the server reads it. */
export function companiesLocked(
  flow: { run_id?: string | null; starting: boolean; starting_at?: string | null; updated_at: string }, now = Date.now(),
): boolean {
  return !!flow.run_id || (flow.starting && now - Date.parse(flow.starting_at ?? flow.updated_at) < 60_000);
}

/** Step 1: the companies table is settled and its documents can be collected. A flow from before the list was confirmed
 * by hand counts as confirmed once it got past step 1. */
export const companiesConfirmed = (flow: { companies_confirmed?: boolean | null; step?: number }) =>
  flow.companies_confirmed ?? (flow.step ?? 1) >= 3;

/** Step 1 reads the flow again every 4 seconds only while its identity run can still change it. */
export const identityPolls = (status: string | null | undefined) => status === "pending" || status === "running";

/** Step 2's document types: the stored code and the label the dropdown and the Type cell show. */
export const DOC_TYPES: [string, string][] = [
  ["annual_report", "Annual report"],
  ["10-K", "Annual report (SEC 10-K)"],
  ["sustainability_report", "Sustainability report"],
  ["DEF-14A", "Proxy statement"],
  ["transition_plan", "Transition plan"],
  ["other", "Other"],
];
export const docTypeLabel = (code: string) => DOC_TYPES.find(([c]) => c === code)?.[1] ?? code;

/** The file types a document can have. */
export const DOC_ACCEPT = ".pdf,.html,.htm,.txt,.xlsx";
export const readable = (filename: string) => DOC_ACCEPT.split(",").some((x) => filename.toLowerCase().endsWith(x));

const LEGAL = new Set("ag se sa nv plc inc corp corporation co company ltd limited llc group holding holdings spa asa ab oyj the kgaa gmbh".split(" "));
const words = (s: string) => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);

/** The one company a file's name points to: its ISIN, LEI, ticker or name as whole words, the longest match first.
 * null when none or two fit equally well; then the user says whose it is. */
export function companyOfFile<C extends { name: string; ticker?: string | null; isin?: string | null; lei?: string | null }>(filename: string, companies: C[]): C | null {
  const file = ` ${words(filename.replace(/\.[^.]+$/, "")).join(" ")} `;
  let best: C | null = null;
  let length = 0;
  for (const c of companies) {
    const own = words(c.name);
    const core = own.filter((w) => !LEGAL.has(w));
    const terms = [(core.length ? core : own).join(" "), c.isin, c.lei, (c.ticker ?? "").length > 2 ? c.ticker : null];
    const hit = Math.max(0, ...terms.map((t) => words(t ?? "").join(" ")).filter((t) => t && file.includes(` ${t} `)).map((t) => t.length));
    if (hit > length) [best, length] = [c, hit];
    else if (hit > 0 && hit === length) best = null;
  }
  return best;
}

/** The document type a file's name says, else the SEC annual report. */
export function docTypeOfFile(filename: string): string {
  const name = ` ${words(filename).join(" ")} `;
  if (/ (10 ?k) /.test(name)) return "10-K";
  if (/ (def ?14a|proxy) /.test(name)) return "DEF-14A";
  if (/ transition /.test(name)) return "transition_plan";
  if (/ (sustainability|esg|csr|nachhaltigkeitsbericht) /.test(name)) return "sustainability_report";
  if (/ (annual report|geschaftsbericht) /.test(name)) return "annual_report";
  return "10-K";
}

/** The id of a field added by hand, shaped like the server's own (`fld_` + 12 hex). Field definitions are keyed
 * by id across all schemas, so a counter (`field_3`) clashed with another schema's third field. */
export const newFieldId = () =>
  `fld_${Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, "0")).join("")}`;


/** What Release asks before it releases: a released version cannot be taken back. */
export const releaseQuestion = (name: string, version: number, companies: number) =>
  `Release ${name} v${version}? A released version cannot be changed or withdrawn.` +
  (companies === 0 ? "" : ` It then extracts ${companies === 1 ? "1 company" : `all ${companies} companies`}.`);

/** The company's own identifiers first, then the security master's that it doesn't already show. */
const SEARCH_ENDED = ["completed", "partially_completed", "failed", "cancelled"];

/** Step 2's line under "Find documents". A search that ended with nothing found says so and what to try. */
export function searchStatusText(status: string, files: number): string {
  if (!SEARCH_ENDED.includes(status)) return files > 0 ? `${files} found so far, still checking other sources…` : "Searching…";
  if (status === "completed" && files === 0)
    return "The search found no documents. Add an ISIN, LEI or CIK in step 1, try the other source, or upload the report.";
  return `Search ${status.replace("_", " ")}.`;
}

/** USER (the id from the user's own list) is left out: "USER RWE" reads like a person, and the table already names the company. */
const listed = (ids: Record<string, string[]>) =>
  Object.entries(ids).filter(([s]) => s !== "USER").flatMap(([s, vs]) => vs.map((v) => `${s} ${v}`));

export function identifierList(r: FlowRow): string[] {
  const own = listed(r.identifiers);
  const master = listed(r.master_identifiers);
  return [...own, ...master.filter((x) => !own.includes(x))];
}

/** Step 2's continue button: the kept files and how many companies they cover; nothing kept, nothing to continue with. */
export function continueFilesLabel(files: Pick<FlowFile, "company_id" | "state">[]): { text: string; disabled: boolean } {
  const kept = files.filter((f) => f.state === "kept");
  const m = new Set(kept.map((f) => f.company_id)).size;
  return { text: `Continue with ${kept.length} ${kept.length === 1 ? "file" : "files"} for ${m} ${m === 1 ? "company" : "companies"}`, disabled: kept.length === 0 };
}

export const previousYear = (today: Date) => today.getFullYear() - 1;

/** Step 3's start button: a released schema (or fixed profile) runs on every company; a draft is tried on one.
 * `name` is null while the chosen schema is still loading, when whether it is a draft is not known yet. */
export function startLabel(name: string | null, version: number | null, released: boolean, companies: number): string {
  if (name === null) return "Loading schema…";
  if (!released) return `Try ${name} on 1 company`;
  return `Extract ${name}${version ? ` v${version}` : ""} for ${companies} ${companies === 1 ? "company" : "companies"}`;
}

/** Under step 3's start button for a draft: a trial covers one company, and Release is what makes it the full run. */
export function draftHint(released: boolean, companies: number, canRelease: boolean): string | null {
  if (released || companies < 2) return null;
  return `A draft runs on one company only. ${canRelease ? "Release it" : "An approver releases it"} to extract all ${companies} companies.`;
}

/** Step 1's line about the flow's identity run; null when none was started. `status` is null while the run's
 * record cannot be read. `again` says whether "Resolve identities" is offered again (the run ended, companies remain). */
export function identityStatus(runId: string | null | undefined, status: string | null, unmatched: number): { text: string; again: boolean } | null {
  if (!runId) return null;
  if (status === null || !SEARCH_ENDED.includes(status)) return { text: "Identity run started.", again: false };
  if (unmatched === 0) return { text: "Identities resolved.", again: false };
  const one = unmatched === 1;
  return {
    text: `The identity run ended (${status.replace("_", " ")}): ${unmatched} ${one ? "company still has" : "companies still have"} no identifier. Add an ISIN, LEI or CIK for ${one ? "it" : "them"}, or try again.`,
    again: true,
  };
}

export const newDocsLine = (added: number) =>
  added > 0 ? `${added} new ${added === 1 ? "document" : "documents"} since the last run` : null;

/** Every company the repeat warning lists needs Skip or Run again before the run can start. */
export const canStart = (rows: Pick<RepeatRow, "company_id" | "kind">[], repeat: Record<string, string>) =>
  rows.every((r) => r.kind !== "same" || r.company_id in repeat);

/** One entry per schema, its newest version: a run saves its schema, so an older version would be stored again as a new one. */
export function newestVersions<T extends { schema_id: string; version: number; name: string }>(all: T[]): T[] {
  const newest = new Map<string, T>();
  for (const s of all) if ((newest.get(s.schema_id)?.version ?? 0) < s.version) newest.set(s.schema_id, s);
  return [...newest.values()].sort((a, b) => a.name.localeCompare(b.name));
}

const LIFECYCLE = new Set(["status", "version", "effective_from"]);
const content = (f: object) =>
  JSON.stringify(Object.keys(f).filter((k) => !LIFECYCLE.has(k)).sort().map((k) => [k, (f as Record<string, unknown>)[k]]));

/** A released field version never changes (the registry refuses it), so an edited released field
 * becomes its next version, a draft. Unchanged and never-released fields keep theirs. */
export function bumpChangedFields<S extends { fields: FieldDefinition[] }>(original: S | null, edited: S): S {
  if (!original) return edited;
  const before = new Map(original.fields.map((f) => [f.field_id, f]));
  return {
    ...edited,
    fields: edited.fields.map((f) => {
      const was = before.get(f.field_id);
      if (!was || was.status !== "released" || content(was) === content(f)) return f;
      return { ...f, version: (was.version ?? 1) + 1, status: "draft" as const };
    }),
  };
}

/** Calls `fn` unless a previous call is still running (then resolves at once): a double click sends once. */
export function singleFlight<A extends unknown[]>(fn: (...args: A) => Promise<void>): (...args: A) => Promise<void> {
  let running = false;
  return async (...args: A) => {
    if (running) return;
    running = true;
    try {
      await fn(...args);
    } finally {
      running = false;
    }
  };
}

type RunTimes = Pick<RunManifest, "status" | "created_at" | "updated_at" | "company_count"> & { estimated_cost_usd: number | null };

/** Step 3, next to the start button: time and cost of the latest finished run of this template, as it was. */
export function lastRunText(runs: RunTimes[]): string {
  const last = runs
    .filter((r) => r.status === "completed" || r.status === "partially_completed")
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  if (!last) return "No earlier run of this template yet, so time and cost are not known. Try it on 1 company first: the run shows both.";
  const min = Math.max(1, Math.round((Date.parse(last.updated_at) - Date.parse(last.created_at)) / 60000));
  const companies = `${last.company_count} ${last.company_count === 1 ? "company" : "companies"}`;
  return last.estimated_cost_usd == null
    ? `The last run of this template took ${min} min for ${companies}; its cost was not recorded.`
    : `The last run of this template took ${min} min and $${last.estimated_cost_usd.toFixed(2)} for ${companies}.`;
}

const TRANSITION_PLAN_TEMPLATE = "transition_plan_indicators";

/** Step 3's template line: the transition-plan template counts its indicators apart from its supporting figures. */
export function presetCountText(p: { preset_id: string; field_count: number }, indicators: number | null): string | null {
  if (p.preset_id !== TRANSITION_PLAN_TEMPLATE) return `${p.field_count} fields`;
  return indicators == null ? null : `${indicators} indicators + ${p.field_count - indicators} supporting figures`;
}
