import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { components } from "../../api/schema.gen";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "./address";
import { storing, readFirst } from "../../lib/storing";

type Schemas = components["schemas"];
export type ThemeState = Schemas["ThemeState"];
export type Description = Schemas["Description"];
export type CompanyScope = Schemas["CompanyScope"];
/** The scope as the server always sends it, every field there. */
export type FullScope = Required<CompanyScope>;
export type ThemeProfile = Schemas["ThemeProfile"];
export type ThemeStudy = Schemas["ThemeStudy"];
export type ThemeCompanies = Schemas["ThemeCompanies"];
export type RunView = Schemas["RunView"];
export type CompanyRating = Schemas["CompanyRating"];
export type Stages = Schemas["Stages"];
export type StageCompany = Schemas["StageCompany"];
export type CompanyReading = Schemas["CompanyReading"];
export type RunPlan = Schemas["ThemeRunPlan"];

/** Why no model read a company's report. Its rating is None because the search found nothing, not because a model judged it. */
export const NOT_READ: Record<NonNullable<CompanyRating["not_read"]>, string> = {
  no_search_word: "No search word in the report",
  no_matching_chunks: "No matching passage in the report",
  not_found: "Not found by any way",
  no_similar_meaning: "No passage with a similar meaning",
  screened_out: "Left out by reranker and NLI",
  known_only: "No report, but ARP knows something",
};

const POLL_MS = 3000;
export const WAIT_MS = 15_000; // for the decision of another person
const at = (t: ThemeRef) => ({ path: { taxonomy_id: t.taxonomyId, version: t.version } });
/** What the theme is about, without a note that only names an internal file. */
export const aboutOf = (s: ThemeState): string => (s.description.includes("tests/golden/") ? "" : s.description);
export const refOf = (s: ThemeState): ThemeRef => ({ taxonomyId: s.taxonomy_id, version: s.version });

const inRun = (t?: ThemeState) => t?.run_status === "running" || t?.run_status === "pending";
const inRunView = (r?: RunView | null) => r?.state === "running" || r?.state === "stopping";
/** The values of the schema are read after the run; the page asks for news as for the run. */
const valuesGoing = (r?: RunView | null) => r?.values?.state === "running" || r?.values?.state === "stopping";

/** The rest of the page changes with these: the run ended, or the reading of its values started or ended. */
const runMovedOn = (before: RunView | null | undefined, now: RunView | null) =>
  before != null && ((inRunView(before) && !inRunView(now)) || before.values?.state !== now?.values?.state);

/** Reads everything a page shows of a theme, except the query `seenBy` that has just been read. `underWayCounts`: a read that has
 * started is not started again. */
const readAgain = (qc: QueryClient, { seenBy, underWayCounts = false }: { seenBy?: "state" | "run"; underWayCounts?: boolean } = {}) =>
  Promise.all(["theme-builder", "theme-graph", "theme-graph-trace"].map((key) =>
    qc.invalidateQueries({ queryKey: [key], predicate: (q) => !seenBy || q.queryKey[1] !== seenBy }, { cancelRefetch: !underWayCounts })));

/** The rest of the page changes with these: the run ended, or another person submitted, approved or sent back. */
const movedOn = (before: ThemeState | undefined, now: ThemeState) =>
  before !== undefined && ((inRun(before) && !inRun(now)) || before.status !== now.status || before.ratings.state !== now.ratings.state);

export const useThemes = () =>
  useQuery({ queryKey: ["theme-builder", "themes"], queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes")) });

/** The theme of the address. Everything shown of it is read again on every `page` and when the window is in front again, since another
 * person may have gone on with it; the theme itself also every few seconds while the server works on it. */
export function useThemeState(t: ThemeRef | null, page: string) {
  const qc = useQueryClient();
  useEffect(() => { void readAgain(qc, { underWayCounts: true }); }, [qc, page]);
  useEffect(() => {
    const inFront = () => { void readAgain(qc, { underWayCounts: true }); };
    window.addEventListener("focus", inFront); // the tab becoming visible is not enough: two windows can stand side by side
    return () => window.removeEventListener("focus", inFront);
  }, [qc]);
  return useQuery({
    queryKey: ["theme-builder", "state", t?.taxonomyId, t?.version],
    enabled: t !== null,
    queryFn: async ({ client, queryKey }) => {
      const now = unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}", { params: at(t!) }));
      if (movedOn(client.getQueryData<ThemeState>(queryKey), now)) void readAgain(client, { seenBy: "state" });
      return now;
    },
    refetchInterval: ({ state: { data } }) => (data?.build.state === "running" || inRun(data) ? POLL_MS : data?.status === "in_review" || data?.ratings.state === "in_review" ? WAIT_MS : false),
  });
}

export const useSchema = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "schema", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/schema", { params: at(t) })),
  });

export const useCompanyList = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "companies", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/companies", { params: at(t) })),
  });

export const useRunView = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "run", t.taxonomyId, t.version],
    queryFn: async ({ client, queryKey }) => {
      const now = unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/run", { params: at(t) }));
      if (runMovedOn(client.getQueryData<RunView | null>(queryKey), now)) void readAgain(client, { seenBy: "run" });
      return now;
    },
    refetchInterval: ({ state: { data } }) => (inRunView(data) || valuesGoing(data) ? POLL_MS : data?.values?.state === "not_started" ? WAIT_MS : false), // the reading of the values starts by itself a moment after the run
  });

/** `submission` belongs to the key: when the ratings are submitted again, an approver who has them open gets the new list. */
export const useRatings = (t: ThemeRef, submission: string | null | undefined) =>
  useQuery({
    queryKey: ["theme-builder", "ratings", t.taxonomyId, t.version, submission ?? ""],
    placeholderData: (before, query) => (query?.queryKey[2] === t.taxonomyId && query.queryKey[3] === t.version ? before : undefined),
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/ratings", { params: at(t) })),
  });

/** How the list came about: at which stage each company of the run stopped, and why; null without a run. */
export const useStages = (t: ThemeRef) =>
  useQuery({
    queryKey: ["theme-builder", "stages", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/stages", { params: at(t) })),
  });

/** What the run read in the company's report; null without a reading. Not asked for a rating that has none. */
export const useReading = (t: ThemeRef, rating: CompanyRating | undefined) =>
  useQuery({
    queryKey: ["theme-builder", "reading", t.taxonomyId, t.version, rating?.company_id, rating?.run_id],
    enabled: rating?.risks != null,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/ratings/{company_id}/reading", {
      params: { path: { ...at(t).path, company_id: rating!.company_id } },
    })),
  });

export const useCompanySources = () =>
  useQuery({ queryKey: ["rd-lab-universe-sources"], queryFn: async () => unwrap(await typedApi.GET("/api/rd-lab/universe-sources")).sources });

/** Everything that writes the settings of a theme (a setting, a profile, a study, a name for them) goes out one after the other, in the order of the
 * clicks: each answer holds all settings, so one that came late would put old ones back. `useIsMutating` with its key says whether any is under way. */
export const settingsQueue = (t: ThemeRef) => ({ scope: { id: `theme-settings-${t.taxonomyId}-${t.version}` }, mutationKey: ["theme-settings", t.taxonomyId, t.version] });
type Queue = ReturnType<typeof settingsQueue>;

/** Runs `action`, then reads everything of the Theme Builder again before `done`. */
export function useThemeAction<V, R>(action: (v: V) => Promise<R>, done?: (result: R, v: V) => void, queue?: Queue) {
  const qc = useQueryClient();
  const readAll = () => readAgain(qc);
  return useMutation({
    ...queue,
    mutationFn: action,
    onSuccess: async (result, v) => {
      await readAll();
      done?.(result, v);
    },
    onError: readAll, // a refusal often means that another person was faster
  });
}

/** Like `useThemeAction`, but after a success only the queries named by `reads` (the part of their key after "theme-builder") are read
 * again, since the rest cannot have changed; a refusal still reads everything. */
export function useThemeEdit<V, R>(action: (v: V) => Promise<R>, reads: (result: R, v: V) => string[], done?: (result: R, v: V) => void, queue?: Queue) {
  const qc = useQueryClient();
  return useMutation({
    ...queue,
    mutationFn: action,
    onSuccess: async (result, v) => {
      const names = reads(result, v);
      await qc.invalidateQueries({ queryKey: ["theme-builder"], predicate: (q) => names.includes(String(q.queryKey[1])) });
      done?.(result, v);
    },
    onError: () => readAgain(qc),
  });
}

/** The steps of a theme that take nothing but the theme itself. */
export type PlainAction = "submit" | "take-back" | "ratings-submit" | "ratings-take-back" | "send";
export const act = (t: ThemeRef, action: PlainAction) =>
  storing(async () => unwrap(await typedApi.POST(`/api/theme-builder/themes/{taxonomy_id}/{version}/${action}`, { params: at(t) })));

/** Approves the submit the user was shown; when it was submitted again since, the server refuses. */
export const approve = (t: ThemeRef, what: "approve" | "ratings-approve", submission: string) =>
  storing(async () => unwrap(await typedApi.POST(`/api/theme-builder/themes/{taxonomy_id}/{version}/${what}`, { params: at(t), body: { submission } })));

export const sendBack = (t: ThemeRef, what: "send-back" | "ratings-send-back", submission: string, reason: string) =>
  storing(async () => unwrap(await typedApi.POST(`/api/theme-builder/themes/{taxonomy_id}/{version}/${what}`, { params: at(t), body: { submission, reason } })));

/** Saves the form: a new theme, or a draft that gets its graph built again. */
export const saveDescription = (t: ThemeRef | null, body: Description) =>
  storing(async () => unwrap(t
    ? await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}", { params: at(t), body })
    : await typedApi.POST("/api/theme-builder/themes", { body })));

export const extendTheme = async (base: ThemeRef, name: string, instruction: string) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/extend", { body: { name, instruction, taxonomy_id: base.taxonomyId, version: base.version } }));

export const startVersion = async (base: ThemeRef, instruction: string) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/versions", { params: at(base), body: { instruction } }));

export const decideBox = (t: ThemeRef, nodeId: string, decision: "approve" | "reject" | "reopen", reason = "") =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/boxes/{node_id}", {
    params: { path: { ...at(t).path, node_id: nodeId } }, body: { decision, reason },
  })));

export const buildSchema = async (t: ThemeRef) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/schema", { params: at(t) }));

/** Releases the draft of the theme's schema, the version the page shows (the server refuses when it was changed since). */
export const approveSchema = async (t: ThemeRef) => {
  const { schema } = await readFirst(async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/schema-draft", { params: at(t) })));
  return storing(async () => unwrap(await typedApi.POST("/api/extraction/schemas/{schema_id}/versions/{version}/release", {
    params: { path: { schema_id: schema.schema_id!, version: schema.version! } }, body: { expected: schema },
  })));
};

export const chooseCompanies = (t: ThemeRef, body: CompanyScope) =>
  storing(async () => unwrap(await typedApi.PUT("/api/theme-builder/themes/{taxonomy_id}/{version}/companies", { params: at(t), body })));

/** `retry`: do the run again with the settings of the newest one, for the companies it could not finish; `companyReading` then stays the run's.
 * `costLimitUsd`: the run stops when the companies it has finished cost this much; null or left out: no limit. */
export const startRun = async (t: ThemeRef, companyIds: string[], retry?: { companyReading: boolean }, costLimitUsd?: number | null) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/run", {
    params: at(t),
    body: { company_ids: companyIds, ...(retry ? { retry: true, company_reading: retry.companyReading } : null), ...(costLimitUsd != null ? { cost_limit_usd: costLimitUsd } : null) } as Schemas["RunIn"],
  }));

/** Keeps the list the saved filters give, without a run. */
export const applyFilters = (t: ThemeRef) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/apply", { params: at(t) })));

export const useProfiles = () =>
  useQuery({ queryKey: ["theme-builder", "profiles"], queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/profiles")) });

export const useStudies = () =>
  useQuery({ queryKey: ["theme-builder", "studies"], queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/studies")) });

/** A taken name is refused unless `replace` is set. */
export const saveSettings = (t: ThemeRef, what: "profile" | "study", name: string, replace: boolean) =>
  storing(async () => unwrap(await typedApi.POST(`/api/theme-builder/themes/{taxonomy_id}/{version}/save-${what}`, { params: at(t), body: { name, replace } })));

export const loadProfile = (t: ThemeRef, name: string) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/use-profile", { params: at(t), body: { name } })));

/** The theme version the study opens, which may be another theme than the one on the page. */
export const openStudy = (name: string) => storing(async () => unwrap(await typedApi.POST("/api/theme-builder/use-study", { body: { name } })));

export const decideCompany = (t: ThemeRef, companyId: string, decision: "belongs" | "left_out" | "open") =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/{company_id}/assignment", {
    params: { path: { ...at(t).path, company_id: companyId } }, body: { decision } as Schemas["AssignmentIn"], // `note` has a default on the server
  })));

export const correctRating = (t: ThemeRef, companyId: string, body: Schemas["CorrectionIn"]) =>
  storing(async () => unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/ratings/{company_id}/correction", {
    params: { path: { ...at(t).path, company_id: companyId } }, body,
  })));

export const exportRatings = async (t: ThemeRef, audience: "public" | "internal") =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/export", { params: at(t), body: { audience } }));

/** What the next run would read, from which companies and at what cost (spec theme-lab-three-pages, slice 1). Not asked while no index is chosen. */
export const useRunPlan = (t: ThemeRef, enabled: boolean) =>
  useQuery({
    queryKey: ["theme-builder", "run-plan", t.taxonomyId, t.version],
    enabled,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/run-plan", { params: at(t) })),
  });

// ---- Run tab of Theme Lab (spec theme-lab-three-pages, slice 3)

export type RunSummary = Schemas["ThemeRunSummary"];

/** Every run of the version, newest first. Read again while a run goes, so the table of all runs follows it. */
export const useRuns = (t: ThemeRef, live: boolean) =>
  useQuery({
    queryKey: ["theme-builder", "runs", t.taxonomyId, t.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/runs", { params: at(t) })),
    refetchInterval: live ? POLL_MS : false,
  });

/** Goes on with a stopped run. `costLimit`: the new limit; left out, the limit of the run stays. */
export const continueRun = async (t: ThemeRef, costLimit?: number | null) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/run/continue", {
    params: at(t), body: costLimit === undefined ? null : { cost_limit_usd: costLimit },
  }));

/** Reads the companies that failed again, as the newest run did, with the cost limit it had. */
export const retryRun = async (t: ThemeRef, companyIds: string[], run: Pick<RunView, "company_reading" | "cost_limit_usd">) =>
  unwrap(await typedApi.POST("/api/theme-builder/themes/{taxonomy_id}/{version}/run", {
    params: at(t), body: { company_ids: companyIds, retry: true, company_reading: run.company_reading, ...(run.cost_limit_usd == null ? {} : { cost_limit_usd: run.cost_limit_usd }) } as Schemas["RunIn"],
  }));
