import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../lib/useSend";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "./api";
import { storing } from "../../../lib/storing";

const KEY = [...DESK, "tracker"];
const SETTINGS = [...DESK, "tracker-settings"];
const ASK_AGAIN_MS = 3000;
const at = (meeting_id: string) => ({ params: { path: { meeting_id } } });

/** Asks again while a check runs. */
export const useTracker = () =>
  useQuery({ queryKey: KEY, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/tracker")), refetchInterval: (q) => (q.state.data?.checking ? ASK_AGAIN_MS : false) });

export const useDraft = (id: string) =>
  useQuery({ queryKey: [...KEY, id, "draft"], gcTime: 0, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/tracker/meetings/{meeting_id}/draft", at(id))) });

export const tracker = {
  check: () => storing(async () => unwrap(await typedApi.POST("/api/engagement/tracker/check"))),
  assign: async (id: string, body: S["AssignIn"]) => unwrap(await typedApi.POST("/api/engagement/tracker/meetings/{meeting_id}/assign", { ...at(id), body })),
  create: async (id: string, body: S["TrackerEntryIn"]) => unwrap(await typedApi.POST("/api/engagement/tracker/meetings/{meeting_id}/entry", { ...at(id), body })),
  link: async (id: string, entry_id: string) => unwrap(await typedApi.POST("/api/engagement/tracker/meetings/{meeting_id}/link", { ...at(id), body: { entry_id } })),
  dismiss: async (id: string, reason: string) => unwrap(await typedApi.POST("/api/engagement/tracker/meetings/{meeting_id}/dismiss", { ...at(id), body: { reason } })),
  reopen: (id: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/tracker/meetings/{meeting_id}/reopen", at(id)))),
};

/** Runs one of `tracker`; the answer is the new page. After an error the page asks again, since somebody else may have been first. */
export function useTrackerChange() {
  const cache = useQueryClient();
  return useSend({
    mutationFn: (send: () => Promise<S["TrackerPage"]>) => send(),
    onSuccess: (page) => { cache.setQueryData(KEY, page); void refreshOthers(cache, KEY); },
    onError: () => void cache.invalidateQueries({ queryKey: KEY, exact: true }),
  });
}

export const useControlSettings = () => useQuery({ queryKey: SETTINGS, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/tracker/settings")) });

export function useSaveControl() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (body: S["SettingsIn"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/tracker/settings", { body }))),
    onSuccess: (saved) => { cache.setQueryData(SETTINGS, saved); void cache.invalidateQueries({ queryKey: KEY }); },
  });
}
