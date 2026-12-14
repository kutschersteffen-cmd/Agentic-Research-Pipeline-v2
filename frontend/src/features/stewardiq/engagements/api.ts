import { typedApi, unwrap } from "../../../api/typedClient";

const at = (programme_id: string) => ({ params: { path: { programme_id } } });
/** The programme routes the worklist client does not have. */
export const universesApi = {
  detail: (id: string) => typedApi.GET("/api/stewardship/programmes/{programme_id}", at(id)).then(unwrap),
  suggestions: (id: string) => typedApi.GET("/api/stewardship/programmes/{programme_id}/suggestions", at(id)).then(unwrap),
  confirm: (id: string) => typedApi.POST("/api/stewardship/programmes/{programme_id}/confirm", at(id)).then(unwrap),
};

export const engagementKeys = {
  all: ["stewardiq", "engagements"] as const,
  records: ["stewardiq", "engagements", "records"] as const,
  worklist: ["stewardiq", "engagements", "worklist"] as const,
  programmes: ["stewardiq", "engagements", "programmes"] as const,
  programme: (id: string) => ["stewardiq", "engagements", "programme", id] as const,
  suggestions: (id: string) => ["stewardiq", "engagements", "suggestions", id] as const,
};
