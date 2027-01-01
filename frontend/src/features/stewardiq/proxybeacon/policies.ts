import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { voteKeys } from "./votes";
import { storing } from "../../../lib/storing";

// Policies and their backtest (spec proxy-desk, slice 4): the calls and the paths.

export type VotingPolicy = S["VotingPolicy"];
export type PolicyComparison = S["PolicyComparison"];
export type ComparisonIn = S["ComparisonIn"];
export type OwnPolicyIn = S["OwnPolicyIn"];

export const policyKeys = {
  list: [...voteKeys.policy, "own"] as const,
  content: (version: number) => [...voteKeys.policy, "version", version] as const,
  tests: (version: number) => [...voteKeys.policy, "tests", version] as const,
  comparison: ["stewardiq", "vote", "desk", "comparison"] as const,
};

const V = "/api/stewardship/voting";

export const policiesApi = {
  list: () => typedApi.GET(`${V}/policies`).then((r) => unwrap(r).policies),
  save: (body: OwnPolicyIn) => storing(() => typedApi.POST(`${V}/policies`, { body }).then((r) => unwrap(r).version)),
  release: (version: number) => storing(() => typedApi.POST(`${V}/policies/{version}/release`, { params: { path: { version } } }).then((r) => unwrap(r))),
  draft: (item_id: string) => typedApi.POST(`${V}/corrections/{item_id}/draft`, { params: { path: { item_id } } }).then((r) => unwrap(r)),
  compare: (body: ComparisonIn) => typedApi.POST(`${V}/comparisons`, { body }).then((r) => unwrap(r)),
  latest: () => typedApi.GET(`${V}/comparisons`, { params: { query: { latest: true } } }).then((r) => unwrap(r).comparisons[0] ?? null),
  loadProvider: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return typedApi.POST(`${V}/provider-file`, { body: { file: "" }, bodySerializer: () => form }).then((r) => unwrap(r).message);
  },
};

export const HOUSE = "House policy";
export const HOUSE_DRAFT = "House policy, draft";
export const inFlight = (c: PolicyComparison | null | undefined): boolean => c?.status === "queued" || c?.status === "running";

export const policyPath = (version: number) => `/proxybeacon/policy?version=${version}`;
export const rulesPath = (version: number) => `/proxybeacon/policy?tab=tests&version=${version}`;
export const BACKTEST_PATH = "/proxybeacon/policy?view=backtest";
