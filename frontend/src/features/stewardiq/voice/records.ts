// The records a person adds to a goal (spec voice-influence, decision 7): their names, documents and one line of text each.
import type { S } from "../../../types";
import type { Detail, NewRecord } from "./api";

export type RecordKind = NewRecord["kind"];
export const RECORDS: Record<RecordKind, string> = {
  reason: "Reason of the request", request: "Request of the goal", change: "Proof of the change", added_value: "Our added value", obstacle: "Obstacle",
  obstacle_removed: "Removal of the obstacle", recognition: "Acknowledgment by the company", role: "Our role in the coalition",
};

const COMPANY = ["Annual or sustainability report", "Company web page", "Press release", "Stock exchange notice", "AGM minutes", "Policy or charter", "Register entry"] as const satisfies S["ChangeRecord"]["document"][];
const OBSTACLE = ["Letter from the company", "Email from the company", "Meeting minutes", ...COMPANY] as const satisfies S["ObstacleRecord"]["document"][];
export const DOCUMENTS: Partial<Record<RecordKind, readonly string[]>> = {
  change: COMPANY, obstacle: OBSTACLE, obstacle_removed: OBSTACLE,
  recognition: ["Email from the company", "Letter from the company", "Joint statement", "Annual or sustainability report", "Press release", "AGM transcript"] satisfies S["RecognitionRecord"]["document"][],
  role: ["Coalition list", "Coalition letter"] satisfies S["RoleRecord"]["document"][],
};
export const ADDED_VALUES = ["Benchmark", "Expert", "Method", "Argument paper", "Proposed milestones"] as const satisfies S["AddedValueRecord"]["value"][];

type Stored = Detail["records"][number];

/** The fields of a stored record in one line. */
export function recordText(r: Stored, requests: S["RequestOut"][], day: (iso: string) => string): string {
  const f = r as Stored & { [field: string]: unknown };
  const request = requests.find((x) => x.key === f.request)?.text;
  const parts = [
    request, Array.isArray(f.terms) && `key terms: ${f.terms.join(", ")}`, f.kind === "change" && `${f.proven} of ${f.total} sub-targets`, f.value, f.text,
    f.document, typeof f.date === "string" && day(f.date), typeof f.quote === "string" && `“${f.quote}”`, f.source,
  ];
  return parts.filter(Boolean).join(", ");
}
