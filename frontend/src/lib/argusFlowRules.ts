import { typedApi, unwrap } from "../api/typedClient";
import type { ArgusFlow, DataPointSchema, ReviewRules, S } from "../types";
import type { RulesChange } from "./argusProjects";
import { storing } from "./storing";
import { GAP } from "./gap.ts";

export const flowRulesApi = {
  save: (id: string, fields: RulesChange, review: ReviewRules) =>
    storing(() => typedApi.PUT("/api/argus/flows/{flow_id}/rules", { params: { path: { flow_id: id } }, body: { fields, review } as S["FlowRules"] }).then((r) => unwrap(r) as ArgusFlow)),
};

/** `schema` as this extraction uses it: its own changes laid over the fields' checks, thresholds and rules. */
export function withRules(schema: DataPointSchema, changes: Record<string, unknown> | null | undefined): DataPointSchema {
  const own = (changes ?? {}) as RulesChange;
  return {
    ...schema,
    fields: schema.fields.map((f) => {
      const c = own[f.field_id];
      if (!c) return f;
      return { ...f, check_config: { ...f.check_config, ...c.check_config } as typeof f.check_config, auto_accept_min: c.auto_accept_min ?? f.auto_accept_min, rules: c.rules ?? f.rules };
    }),
  };
}

/** The closed Rules section in one line. */
export function rulesLine(flow: Pick<ArgusFlow, "project_id" | "project_review" | "field_rules" | "review_rules">): string {
  const n = Object.keys(flow.field_rules ?? {}).length;
  const review = (flow.project_id ? flow.project_review : flow.review_rules) as Partial<ReviewRules> | null;
  const always = review?.always_review_fields?.length ?? 0;
  return [
    flow.project_id ? "As in the project" : n ? `${n} ${n === 1 ? "field" : "fields"} changed for this extraction` : "As in the schema",
    review?.sample_pct ? `${review.sample_pct}% of accepted values reviewed` : null,
    always ? `${always} ${always === 1 ? "field" : "fields"} always reviewed` : null,
  ].filter(Boolean).join(GAP);
}
