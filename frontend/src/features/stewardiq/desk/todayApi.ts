import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../lib/useSend";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "./api";
import { storing } from "../../../lib/storing";

export type Scope = "mine" | "team";

export const useToday = (scope: Scope, enabled: boolean) =>
  useQuery({ enabled, queryKey: [...DESK, "today", scope], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/today", { params: { query: { scope } } })) });

export function useLoadCalendar() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return unwrap(await typedApi.POST("/api/engagement/desk/calendar", { body: { file: "" }, bodySerializer: () => form }));
    },
    onSuccess: () => cache.invalidateQueries({ queryKey: [...DESK, "today"] }),
  });
}

/** Takes a calendar entry off Today for good. */
export function useDismiss() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (event_id: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/calendar/events/{event_id}/dismiss", { params: { path: { event_id } } }))),
    onSuccess: () => cache.invalidateQueries({ queryKey: [...DESK, "today"] }),
  });
}

export const useDeskSearch = (q: string) =>
  useQuery({ queryKey: [...DESK, "search", q], enabled: q.length > 1, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/search", { params: { query: { q } } })) });

/** Whether a model can read notes; false until the answer is there. */
export const useModelReady = (): boolean | undefined =>
  useQuery({ queryKey: [...DESK, "model"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/model")) }).data?.ready;

export const readNotes = async (body: S["NotesIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/notes/read", { body })).fields;

export async function fileText(file: File): Promise<string> {
  const form = new FormData();
  form.append("file", file);
  return unwrap(await typedApi.POST("/api/engagement/desk/meetings/text", { body: { file: "" }, bodySerializer: () => form })).text;
}
export const splitQuestions = async (text: string) => unwrap(await typedApi.POST("/api/engagement/desk/meetings/questions", { body: { text } })).questions;
export const readMeeting = async (body: S["MeetingToRead"]) => unwrap(await typedApi.POST("/api/engagement/desk/meetings/read", { body }));

/** Runs a call that stores a contact; afterwards everything that shows engagements asks again. */
export function useStore<Body, Answer>(send: (body: Body) => Promise<Answer>) {
  const cache = useQueryClient();
  return useSend({
    mutationFn: send,
    onSuccess: () => { void refreshOthers(cache); void cache.invalidateQueries({ queryKey: ["ledger"] }); },
  });
}
export const saveMeeting = async (body: S["MeetingIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/meetings", { body })).contacts;
