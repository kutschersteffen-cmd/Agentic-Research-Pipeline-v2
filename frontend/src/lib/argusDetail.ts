import type { ExtractedField, ExtractionRecord } from "../types";
import { fieldItemKey } from "./reviewKeys.ts";

/** The detail of one value in the Argus flow: `#/argus/<flow>/5/<item key>`. */
export const detailHref = (flowId: string, itemKey: string) => `#/argus/${flowId}/5/${encodeURIComponent(itemKey)}`;
/** The value's document, in the run the value was found in. */
export const sourceHref = (flowId: string, itemKey: string, runId: string) => `${detailHref(flowId, itemKey)}/source/${encodeURIComponent(runId)}`;

/** The stored field a result row shows, from its run's records. */
export function fieldOf(records: ExtractionRecord[], runId: string, companyId: string, key: string): { record: ExtractionRecord; field: ExtractedField } | null {
  const record = records.find((r) => r.run_id === runId && r.company_id === companyId);
  const field = record?.fields.find((f) => fieldItemKey(record, f) === key);
  return record && field ? { record, field } : null;
}

