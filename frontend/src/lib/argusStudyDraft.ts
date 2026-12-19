import { api } from "../api/client";
import { companiesSummary } from "./argusStart";
import type { ArgusDraft, ArgusFlow } from "../types";

export interface StudyCloneClient {
  getArgusFlow: typeof api.getArgusFlow;
  addFlowCompanies: typeof api.addFlowCompanies;
  patchArgusFlow: typeof api.patchArgusFlow;
}

/** Readable option label for a saved Argus study/draft in Step 1's "Load saved study as draft" picker. */
export function savedStudyLabel(d: ArgusDraft): string {
  const who = d.companies.length > 0 ? companiesSummary(d.companies.map((c) => c.name)) : d.flow_id;
  const tag = d.schema_choice?.schema_id ?? d.settings?.profile ?? "Standard";
  const status = d.run_id ? `run ${d.run_id}` : "draft";
  return `${who} · ${tag} (${status})`;
}

/** Clones a saved Argus study's universe, reporting year, document source, schema choice, and profile settings
 * into the target editable draft flow without duplicating companies already present. */
export async function cloneStudyIntoFlow(
  targetFlowId: string,
  existingCompanies: ArgusFlow["companies"],
  sourceFlowId: string,
  client: StudyCloneClient = api,
): Promise<{ flow: ArgusFlow; addedCompanies: number }> {
  const source = await client.getArgusFlow(sourceFlowId);
  const existingKeys = new Set(
    existingCompanies.flatMap((c) => [c.company_id.toLowerCase(), c.name.trim().toLowerCase()]),
  );

  let latest: ArgusFlow | null = null;
  let addedCompanies = 0;
  for (const c of source.companies) {
    const idKey = c.company_id.toLowerCase();
    const nameKey = c.name.trim().toLowerCase();
    if (existingKeys.has(idKey) || existingKeys.has(nameKey)) continue;
    existingKeys.add(idKey);
    existingKeys.add(nameKey);
    latest = await client.addFlowCompanies(targetFlowId, {
      company: {
        name: c.name,
        ...(c.ticker ? { ticker: c.ticker } : {}),
        ...(c.isin ? { isin: c.isin } : {}),
        ...(c.lei ? { lei: c.lei } : {}),
        ...(c.cik ? { cik: c.cik } : {}),
      },
    });
    addedCompanies++;
  }

  latest = await client.patchArgusFlow(targetFlowId, {
    ...(source.reporting_year != null ? { reporting_year: source.reporting_year } : {}),
    ...(source.source ? { source: source.source } : {}),
    ...(source.schema_choice ? { schema_choice: source.schema_choice } : {}),
    ...(source.settings ? { settings: source.settings } : {}),
  });

  return { flow: latest, addedCompanies };
}
