import { typedApi, unwrap } from "../../../../api/typedClient";
import type { S } from "../../../../types";
import type { Content } from "./rule";
import { storing } from "../../../../lib/storing";

// The calls of the Voting Policy Engine (spec proxy-desk-rules-builder, slice 2 routes): own criteria, entered values, trying a rule,
// evaluating a version without storing it, and the housekeeping of policies.

const V = "/api/stewardship/voting";

export type CriterionIn = S["CriterionIn"];
export type RuleTrialMeeting = S["RuleTrialMeeting"];
export type Evaluations = S["Evaluations"];

export const engineKeys = {
  // Their own root, so that refreshing the list of policies does not refetch every trial of a rule.
  criteria: ["stewardiq", "vote", "engine", "criteria"] as const,
};

const version = (v: number) => ({ params: { path: { version: v } } });

export const engineApi = {
  criteria: () => typedApi.GET(`${V}/criteria`).then((r) => unwrap(r).criteria),
  addCriterion: (body: CriterionIn) => storing(() => typedApi.POST(`${V}/criteria`, { body }).then((r) => unwrap(r))),
  deleteCriterion: (key: string) => storing(() => typedApi.DELETE(`${V}/criteria/{key}`, { params: { path: { key } } }).then((r) => unwrap(r))),
  putValue: (meeting_id: string, key: string, value: number | boolean | null, director_name?: string) =>
    storing(() => typedApi.PUT(`${V}/meetings/{meeting_id}/values/{key}`, { params: { path: { meeting_id, key } }, body: { value, director_name: director_name ?? null } }).then((r) => unwrap(r))),
  evaluations: (content: Content, baseline_version: number) =>
    typedApi.POST(`${V}/evaluations`, { body: { content: content as unknown as Record<string, unknown>, baseline_version } }).then((r) => unwrap(r)),
  evaluationsOn: (content: Content, meeting_ids: string[]) =>
    typedApi.POST(`${V}/evaluations`, { body: { content: content as unknown as Record<string, unknown>, meeting_ids } }).then((r) => unwrap(r)),
  tryRule: (body: S["RuleTrialIn"]) => typedApi.POST(`${V}/rules/try`, { body }).then((r) => unwrap(r)),
  rename: (v: number, name: string, description: string | null) => storing(() => typedApi.POST(`${V}/policies/{version}/rename`, { ...version(v), body: { name, description } }).then((r) => unwrap(r).version)),
  hide: (v: number) => storing(() => typedApi.DELETE(`${V}/policies/{version}`, version(v)).then((r) => unwrap(r))),
  restore: (v: number) => storing(() => typedApi.POST(`${V}/policies/{version}/restore`, version(v)).then((r) => unwrap(r))),
  examples: () => storing(() => typedApi.POST(`${V}/policies/examples`).then((r) => unwrap(r).added)),
};
