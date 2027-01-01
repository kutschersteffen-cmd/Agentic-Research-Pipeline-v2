import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "../desk/api";
import { storing } from "../../../lib/storing";

export type Goal = S["VoiceGoal"];
export type Detail = S["VoiceDetail"];
export type NewRecord =
  S["ReasonRecord"] | S["RequestRecord"] | S["ChangeRecord"] | S["AddedValueRecord"] | S["ObstacleRecord"] | S["ObstacleRemovedRecord"] | S["RecognitionRecord"] | S["RoleRecord"];

const VOICE = [...DESK, "voice"];
const goalKey = (id: string) => [...VOICE, id];
const at = (objective_id: string) => ({ params: { path: { objective_id } } });
const record = (objective_id: string, record_id: string) => ({ params: { path: { objective_id, record_id } } });
const link = (objective_id: string, link_id: string) => ({ params: { path: { objective_id, link_id } } });

export const useVoice = () => useQuery({ queryKey: VOICE, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/voice")) });

export const useVoiceGoal = (id: string) =>
  useQuery({ queryKey: goalKey(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/voice/{objective_id}", at(id))) });

/** What a person does to the record of a goal; every answer is the goal as it is now. */
export const changes = {
  add: (id: string, body: NewRecord) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/voice/{objective_id}/records", { ...at(id), body }))),
  excludeRecord: (id: string, recordId: string, body: S["WhyExcluded"]) =>
    storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/voice/{objective_id}/records/{record_id}/exclude", { ...record(id, recordId), body }))),
  restoreRecord: (id: string, recordId: string, body: S["Seen"]) =>
    storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/voice/{objective_id}/records/{record_id}/restore", { ...record(id, recordId), body }))),
  link: (id: string, linkId: string, body: S["GoalLinkIn"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/voice/{objective_id}/links/{link_id}", { ...link(id, linkId), body }))),
  excludeLink: (id: string, linkId: string, body: S["WhyExcluded"]) =>
    storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/voice/{objective_id}/links/{link_id}/exclude", { ...link(id, linkId), body }))),
  restoreLink: (id: string, linkId: string, body: S["Seen"]) =>
    storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/voice/{objective_id}/links/{link_id}/restore", { ...link(id, linkId), body }))),
};

/** Runs one of `changes`; its answer is shown and every list asks again. What was typed stays when it is refused. */
export function useVoiceChange(id: string) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (send: () => Promise<Detail>) => send(),
    onSuccess: (goal) => { cache.setQueryData(goalKey(id), goal); void refreshOthers(cache, goalKey(id)); },
    onError: () => void cache.invalidateQueries({ queryKey: goalKey(id) }), // someone else may have changed it: the next try carries the version of now
  });
}

export const downloadVoiceCsv = () => downloadFile(`${API_BASE}/api/engagement/desk/voice/file`, "voice-influence.csv");
