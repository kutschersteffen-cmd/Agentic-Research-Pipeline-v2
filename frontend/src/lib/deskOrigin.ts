import type { ArgusFlow, DeskScopeItem } from "../types";

export const MAX_SCOPE = 50; // the server's scope limit

/** The Research Desk scope an extraction hands over (`#/argus/desk?flow=<id>`): the companies that have a kept,
 *  non-duplicate file, or every company when none has; and the sentence the banner shows. */
export function flowScope(flow: Pick<ArgusFlow, "companies" | "files">): { scope: DeskScopeItem[]; banner: string } {
  const kept = flow.files.filter((f) => f.state === "kept" && f.duplicate_of === null);
  const withFiles = new Set(kept.map((f) => f.company_id));
  const chosen = flow.companies.some((c) => withFiles.has(c.company_id)) ? flow.companies.filter((c) => withFiles.has(c.company_id)) : flow.companies;
  const companies = chosen.slice(0, MAX_SCOPE);
  const docs = kept.filter((f) => companies.some((c) => c.company_id === f.company_id)).length;
  return {
    scope: companies.map((c) => ({ kind: "company", ref: c.company_id, label: c.name })),
    banner: `From an extraction: ${companies.length} ${companies.length === 1 ? "company" : "companies"} with ${docs} ${docs === 1 ? "document" : "documents"}.`,
  };
}

/** The scope a run hands over (`#/argus/desk?run=<id>`): the run, as one chip. */
export function runScope(runId: string): { scope: DeskScopeItem[]; banner: string } {
  const short = runId.slice(0, 8);
  return { scope: [{ kind: "run", ref: runId, label: `Run ${short}` }], banner: `From run ${short}: its companies.` };
}
