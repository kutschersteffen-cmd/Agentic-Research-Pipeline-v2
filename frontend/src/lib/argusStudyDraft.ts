import { savedApi } from "./argusSaved";
import { companiesSummary } from "./argusStart";
import { when } from "./runs";
import type { ArgusDraft, ArgusFlow } from "../types";
import { GAP } from "./gap.ts";

/** Readable option label for a saved Argus study/draft in Step 1's "Load saved study as draft" picker: its name once it was saved under one. */
export function savedStudyLabel(d: ArgusDraft): string {
  if (d.name) return d.name;
  const who = d.companies.length > 0 ? companiesSummary(d.companies.map((c) => c.name)) : "No companies yet";
  const schema = d.schema_choice?.schema_id;
  const tag = schema ? schema.replace(/_/g, " ") : d.settings?.profile ?? "Standard";
  return `${who}${GAP}${tag} (${d.run_id ? "run" : "draft"} of ${when(d.created_at)})`;
}

/** Copies a saved study (companies, year, documents, schema, settings and rules) into the target draft; the server adds each
 * company once. Says how many companies it brought. */
export async function cloneStudyIntoFlow(
  targetFlowId: string,
  existingCompanies: ArgusFlow["companies"],
  sourceFlowId: string,
  client: Pick<typeof savedApi, "useStudy"> = savedApi,
): Promise<{ flow: ArgusFlow; addedCompanies: number }> {
  const flow = await client.useStudy(targetFlowId, sourceFlowId);
  return { flow, addedCompanies: flow.companies.length - existingCompanies.length };
}
