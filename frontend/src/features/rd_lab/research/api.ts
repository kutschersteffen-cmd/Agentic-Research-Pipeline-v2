import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { versionOf, type Contents, type FolderLine, type FolderView, type GivenFigures, type Step, type WatchChoice } from "./contents";
import { storing } from "../../../lib/storing";

const POLL_MS = 3000;
const LIST = ["research-folders"];
const folderKey = (folderId: string) => ["research-folder", folderId];
const works = (folder: FolderLine | undefined) => folder?.run?.state === "running" || folder?.watch_phase === "running";
const at = (folderId: string) => ({ path: { folder_id: folderId } });

/** Every folder; read again while an agent works on one. */
export const useFolders = () =>
  useQuery({
    queryKey: LIST,
    queryFn: async () => unwrap(await typedApi.GET("/api/research-folders")),
    refetchInterval: ({ state: { data } }) => (Array.isArray(data) && data.some(works) ? POLL_MS : false),
  });

export function useFolder(folderId: string | null) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: folderKey(folderId ?? ""),
    enabled: folderId !== null,
    queryFn: async ({ queryKey }) => {
      const before = qc.getQueryData<FolderView>(queryKey);
      const now = unwrap(await typedApi.GET("/api/research-folders/{folder_id}", { params: at(folderId!) }));
      if (works(before) && !works(now)) void qc.invalidateQueries({ queryKey: LIST });
      return now;
    },
    refetchInterval: ({ state: { data } }) => (works(data) ? POLL_MS : false),
  });
}

/** Runs `action` and shows the folder it answers with. A refusal often means that somebody else was faster, so the folder is read again. */
export function useFolderAction<V>(folderId: string, action: (v: V) => Promise<FolderView>, done?: (folder: FolderView) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: (folder) => {
      qc.setQueryData(folderKey(folder.folder_id), folder);
      void qc.invalidateQueries({ queryKey: LIST });
      done?.(folder);
    },
    onError: () => { void qc.invalidateQueries({ queryKey: folderKey(folderId) }); },
  });
}

export const createFolder = (title: string) => storing(async () => unwrap(await typedApi.POST("/api/research-folders", { body: { title } })));

export const saveStep = <S extends Step>(folder: FolderView, step: S, content: Contents[S]) =>
  storing(async () => unwrap(await typedApi.PUT("/api/research-folders/{folder_id}/steps/{step}", {
    params: { path: { folder_id: folder.folder_id, step } }, body: { version: versionOf(folder, step), content },
  })));

export const startAgent = async (folderId: string) => unwrap(await typedApi.POST("/api/research-folders/{folder_id}/run", { params: at(folderId) }));

/** Approves the version the person was shown; the agent goes on unless that was the last step. */
export async function approve(folder: FolderView, step: Step) {
  const approved = await storing(async () => unwrap(await typedApi.POST("/api/research-folders/{folder_id}/steps/{step}/approve", {
    params: { path: { folder_id: folder.folder_id, step } }, body: { version: versionOf(folder, step) },
  })));
  return approved.next_step === null ? approved : storing(() => startAgent(folder.folder_id));
}

/** Takes an objection off the check; when nothing else is left to clear up, the agent writes the report. */
export async function overrule(folder: FolderView, problem: string, reason: string) {
  const now = await storing(async () => unwrap(await typedApi.POST("/api/research-folders/{folder_id}/check/overrule", {
    params: at(folder.folder_id), body: { version: versionOf(folder, "check"), problem, reason },
  })));
  return now.next_state === "problem" ? now : storing(() => startAgent(folder.folder_id));
}

const giveFigures = (folderId: string, given: GivenFigures) =>
  storing(async () => unwrap(await typedApi.PUT("/api/research-folders/{folder_id}/figures", { params: at(folderId), body: given })));

/** New figures of a company; the agent then proposes the assumptions again. */
export async function enterFigures(folderId: string, given: GivenFigures) {
  await giveFigures(folderId, given);
  return storing(() => startAgent(folderId));
}

/** Looks for reports filed since and reads them; the first call starts the watch. */
export const readReports = async (folderId: string) => unwrap(await typedApi.POST("/api/research-folders/{folder_id}/watch", { params: at(folderId) }));

export const saveLimits = (folderId: string, limits: Record<string, [number, number]>) =>
  storing(async () => unwrap(await typedApi.PUT("/api/research-folders/{folder_id}/watch/limits", { params: at(folderId), body: { limits } })));

/** Decides on the reports the person was shown: the newest one of each company. */
export const decide = async (folder: FolderView, choice: WatchChoice, reason: string) => {
  const newest = new Map(folder.watch?.reports.map((r) => [r.company, r.accession]));
  return storing(async () => unwrap(await typedApi.POST("/api/research-folders/{folder_id}/watch/decision", { params: at(folder.folder_id), body: { choice, reason, reports: [...newest.values()] } })));
};

export const exportFolder = (folderId: string) => downloadFile(`${API_BASE}/api/research-folders/${encodeURIComponent(folderId)}/export`, `${folderId}.zip`);

/** For each company, the 10-K the agent would take its figures from, or why there is none. */
export const useFilingYears = (companies: string[]) =>
  useQueries({
    queries: companies.map((company) => ({
      queryKey: ["research-filing-year", company],
      queryFn: async () => unwrap(await typedApi.GET("/api/research-folders/filing-year", { params: { query: { company } } })),
      retry: false,
      staleTime: 300_000,
    })),
  });

export const useCompanyNames = (typed: string) =>
  useQuery({
    queryKey: ["research-company-names", typed],
    enabled: typed.length > 1,
    queryFn: async () => unwrap(await typedApi.GET("/api/companies", { params: { query: { q: typed, limit: 8 } } })).map((c) => c.name),
    staleTime: 300_000,
  });
