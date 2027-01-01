import { typedApi, unwrap } from "../../../api/typedClient";
import type { S, Served } from "../../../types";
import { storing } from "../../../lib/storing";

// What the Data Checks pages read and send (spec data-checks, slice 2). Every key starts with "data-hub", "checks".

export type ChecksState = Served<S["ChecksState"]>;
export type Rule = ChecksState["rules"][number];

type KnownFrom = { kind: "document"; title: string } | { kind: "theme_run" } | null;
type Accepted = { reason?: string; by?: string; at?: string };
export type CompanyHit = Accepted & { key: string; name: string; country: string | null; number: string | null; held_in: string[]; known_from: KnownFrom };
export type ValueHit = Accepted & {
  key: string; name: string; company_id: string; field: string; period_end: string | null; value: string | null; unit: string | null; status: string;
  run_id: string | null; run_type: string | null; doc_id: string | null; document: string | null; page: number | null; quote: string | null;
};
export type LinkHit = Accepted & { key: string; relation: string; from: string; to: string };
type FieldHit = Accepted & { key: string };
export type Hit = CompanyHit | ValueHit | LinkHit | FieldHit;
export type RuleView = { rule: Rule; total: number; hits: Hit[]; accepted: Hit[] };

const KEY = ["data-hub", "checks"] as const;
const SECOND_MS = 1000;

/** The six rules and their last result. Read every second while a check runs. */
export const checksQuery = {
  queryKey: KEY,
  queryFn: () => typedApi.GET("/api/data-hub/checks").then((r) => unwrap(r) as ChecksState),
  refetchInterval: ({ state }: { state: { data?: ChecksState } }) => (state.data?.checking ? SECOND_MS : (false as const)),
};
export const ruleQuery = (rule_id: string) => ({
  queryKey: [...KEY, "rule", rule_id] as const,
  queryFn: () => typedApi.GET("/api/data-hub/checks/{rule_id}", { params: { path: { rule_id } } }).then((r) => unwrap(r) as unknown as RuleView),
});

export const startCheck = () => storing(() => typedApi.POST("/api/data-hub/checks").then((r) => unwrap(r)));
export const acceptGap = (rule_id: string, key: string, reason: string) =>
  storing(() => typedApi.POST("/api/data-hub/checks/{rule_id}/accept", { params: { path: { rule_id } }, body: { key, reason } }).then((r) => unwrap(r)));
export const reopenGap = (rule_id: string, key: string) =>
  storing(() => typedApi.POST("/api/data-hub/checks/{rule_id}/reopen", { params: { path: { rule_id } }, body: { key } }).then((r) => unwrap(r)));
export const setSector = (company_id: string, sector: string) =>
  storing(() => typedApi.POST("/api/data-hub/master/companies/{company_id}/sector", { params: { path: { company_id } }, body: { sector } }).then((r) => unwrap(r)));

export const MODEL_FILES = [
  { file: "ontology.ttl", name: "What things are", text: "The kinds and links, with definitions (OWL)" },
  { file: "mapping.ttl", name: "Where they are stored", text: "Table and column of each kind and link (R2RML)" },
  { file: "rules.ttl", name: "Which rules hold", text: "The six rules below (SHACL)" },
] as const;
export const SECTORS = [
  "Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy", "Financials", "Health Care", "Industrials", "Information Technology", "Materials", "Real Estate", "Utilities",
] as const;
