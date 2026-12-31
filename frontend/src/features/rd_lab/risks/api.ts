import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import type { components } from "../../../api/schema.gen";
import { typedApi, unwrap } from "../../../api/typedClient";
import { storing, afterwards } from "../../../lib/storing";

type Schemas = components["schemas"];
export type Work = Schemas["RisksState"];
export type Overview = Awaited<ReturnType<typeof getOverview>>;
export type Category = Overview["categories"][number];
export type Company = Overview["companies"][number];
export type Similarity = NonNullable<Overview["wording"]>;
export type RiskDetail = Schemas["RiskDetail"];
export type Years = Schemas["RiskYears"];
export type Scope = Schemas["RiskScope"];
export type Shock = Required<Schemas["RiskShock"]>;
export type Effect = Schemas["RiskEffect"];
export type Theses = Schemas["RiskTheses"];
export type Thesis = Schemas["RiskThesis"];
export type ReportedTariffs = Schemas["ReportedTariffs"];
export type CompanyValue = Schemas["CompanyRiskValue"];

const POLL_MS = 3000;
const ALL = ["company-risks"];
const WORK = [...ALL, "work"];
const theses = (key: string) => [...ALL, "theses", key];
const runs = (run: { state: string } | null | undefined) => run?.state === "running";
export const works = (work: Work | undefined) => runs(work?.run) || runs(work?.years_run);

/** The candidate for a new category waits for a decision. */
export const candidateOpen = (work: Work) => work.decisions.losses === "open" && work.losses_companies > 0;

/** Where the collection stands; read again while ARP works on it. When a run ends, everything it wrote is read again. */
export function useWork() {
  const qc = useQueryClient();
  return useQuery({
    queryKey: WORK,
    queryFn: async () => {
      const before = qc.getQueryData<Work>(WORK);
      const now = unwrap(await typedApi.GET("/api/company-risks"));
      if (works(before) && !works(now)) void qc.invalidateQueries({ queryKey: ALL, predicate: ({ queryKey }) => queryKey[1] !== "work" });
      return now;
    },
    refetchInterval: ({ state: { data } }) => (works(data) ? POLL_MS : false),
  });
}

const getOverview = async () => unwrap(await typedApi.GET("/api/company-risks/overview"));

export const useOverview = (enabled = true) =>
  useQuery({ queryKey: [...ALL, "overview"], enabled, staleTime: 300_000, queryFn: getOverview });

export const useRisk = (key: string) =>
  useQuery({ queryKey: [...ALL, "risk", key], staleTime: 300_000, queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/risks/{key}", { params: { path: { key } } })) });

export const useYears = () =>
  useQuery({ queryKey: [...ALL, "years"], staleTime: 300_000, queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/years")) });

/** Without a `shock` the server answers with the one that fits the risk. The last answer stays on the screen while a new one is worked out. */
export const useEffectOf = (key: string, shock: Shock | null) =>
  useQuery({
    queryKey: [...ALL, "effect", key, shock],
    staleTime: 300_000,
    placeholderData: (before) => before,
    queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/risks/{key}/effect", { params: { path: { key }, query: shock ?? {} } })),
  });

export const useReportedTariffs = () =>
  useQuery({ queryKey: [...ALL, "tariffs"], staleTime: 300_000, queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/tariffs/reported")) });

export const useThemeRisks = (taxonomyId: string) =>
  useQuery({ queryKey: [...ALL, "theme", taxonomyId], staleTime: 300_000, queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/themes/{taxonomy_id}", { params: { path: { taxonomy_id: taxonomyId } } })) });

export const useNamers = (word: string[]) =>
  useQuery({ queryKey: [...ALL, "namers", word], staleTime: 300_000, queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/namers", { params: { query: { word } } })) });

export const useTheses = (key: string) =>
  useQuery({
    queryKey: theses(key),
    queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/risks/{key}/theses", { params: { path: { key } } })),
    refetchInterval: ({ state: { data } }) => (runs(data?.run) ? POLL_MS : false),
  });

export const useCompanyValue = (companyId: string) =>
  useQuery({ queryKey: [...ALL, "value", companyId], queryFn: async () => unwrap(await typedApi.GET("/api/company-risks/companies/{company_id}/value", { params: { path: { company_id: companyId } } })) });

/** Runs `action`, then reads again what it changed: the state of the work and `also`. */
export function useRiskAction<V, R>(action: (v: V) => Promise<R>, also: QueryKey[] = [], done?: (answer: R) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: done,
    onSettled: (_, error) => afterwards(error, Promise.all([WORK, ...also].map((queryKey) => qc.invalidateQueries({ queryKey })))),
  });
}

export const NAMES: QueryKey[] = [[...ALL, "overview"]];
export const THESES = (key: string): QueryKey[] => [theses(key), ["research-folders"]];
export const FOLDERS: QueryKey[] = [["research-folders"], [...ALL, "value"]];

export const collect = async (scope: Scope) => unwrap(await typedApi.POST("/api/company-risks/collect", { body: scope }));
export const compareYears = async (sector: string) => unwrap(await typedApi.POST("/api/company-risks/years", { body: { sector } }));
export const decideLosses = (choice: Work["decisions"]["losses"]) => storing(async () => unwrap(await typedApi.PUT("/api/company-risks/losses", { body: { choice } })));
export const rename = (key: string, name: string) => storing(async () => unwrap(await typedApi.PUT("/api/company-risks/names/{key}", { params: { path: { key } }, body: { name } })));
export const proposeTheses = async (key: string) => unwrap(await typedApi.POST("/api/company-risks/risks/{key}/theses", { params: { path: { key } } }));
export const decideThesis = (key: string, thesisId: string, choice: Thesis["choice"]) =>
  storing(async () => unwrap(await typedApi.PUT("/api/company-risks/risks/{key}/theses/{thesis_id}", { params: { path: { key, thesis_id: thesisId } }, body: { choice } })));
export const researchCompanyRisk = async (key: string, companyId: string) =>
  unwrap(await typedApi.POST("/api/company-risks/risks/{key}/companies/{company_id}/research", { params: { path: { key, company_id: companyId } } }));
