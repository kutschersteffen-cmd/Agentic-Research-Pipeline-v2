import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../lib/useSend";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "./api";
import { AlreadyOpen, type OnePage, type Row, type State } from "./engagements";
import { storing } from "../../../lib/storing";

const pageKey = (id: string) => [...DESK, "engagement", id];
const votesKey = (id: string) => [...pageKey(id), "votes"];
const at = (engagement_id: string) => ({ params: { path: { engagement_id } } });

export const useEngagements = (state: State) =>
  useQuery({
    queryKey: [...DESK, "engagements", state],
    queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/engagements", { params: { query: { state } } })).engagements,
  });

export const useEngagement = (id: string) =>
  useQuery({ queryKey: pageKey(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/engagements/{engagement_id}", at(id))) });

/** What a person does to one engagement; every answer is the engagement as it is now. */
export const actions = {
  goal: async (id: string, body: S["GoalIn"]) => unwrap(await typedApi.PUT("/api/engagement/desk/engagements/{engagement_id}/goal", { ...at(id), body })),
  wait: (id: string, days: number) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/wait", { ...at(id), body: { days } }))),
  escalate: async (id: string, body: S["EscalateIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/escalate", { ...at(id), body })),
  joint: async (id: string, body: S["JointIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/joint", { ...at(id), body })),
  jointCheck: (id: string, body: S["JointCheckIn"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/joint/check", { ...at(id), body }))),
  askView: (id: string, body: S["AskViewIn"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/investment-view", { ...at(id), body }))),
  answerView: (id: string, body: S["AnswerViewIn"]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/engagements/{engagement_id}/investment-view", { ...at(id), body }))),
  handOver: (id: string, body: S["HandOverIn"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/hand-over", { ...at(id), body }))),
  check: async (engagement_id: string, commitment_id: string, body: S["CheckIn"]) =>
    unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/promises/{commitment_id}/check", { params: { path: { engagement_id, commitment_id } }, body })),
  close: async (id: string, body: S["CloseIn"]) => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/close", { ...at(id), body })),
  reopen: async (id: string, reason: string) => unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/reopen", { ...at(id), body: { reason } })),
};

/** Everything else that shows engagements asks again; `answered` holds what the call just brought. */
function useRefresh() {
  const cache = useQueryClient();
  return (answered?: string[]) => {
    void refreshOthers(cache, answered);
    void cache.invalidateQueries({ queryKey: ["ledger"] });
  };
}

/** Runs one of `actions` and shows its answer, which names its engagement: one hook may serve several. In the lists the new lead stands at once, not only when they are read again. */
export function useEngagementChange() {
  const cache = useQueryClient();
  const refresh = useRefresh();
  return useSend({
    mutationFn: (send: () => Promise<OnePage>) => send(),
    onSuccess: (page) => {
      const id = page.engagement_id;
      cache.setQueryData(pageKey(id), page);
      cache.setQueriesData<Row[]>({ queryKey: [...DESK, "engagements"] }, (rows) => rows?.map((r) => (r.engagement_id === id ? { ...r, lead: page.lead } : r)));
      refresh(pageKey(id));
    },
  });
}

/** The engagements with a vote that waits for a person. */
export const useVotesToCheck = (enabled: boolean) =>
  useQuery({ queryKey: [...DESK, "votes-to-check"], enabled, queryFn: async () => new Set(unwrap(await typedApi.GET("/api/engagement/desk/votes-to-check")).engagement_ids) });

export const useGoalVotes = (id: string) =>
  useQuery({ queryKey: votesKey(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/engagements/{engagement_id}/votes", at(id))) });

const ofMeeting = (engagement_id: string, meeting_id: string) => ({ params: { path: { engagement_id, meeting_id } } });
export const voteActions = {
  note: async (id: string, meeting: string, body: S["GoalVoteNoteIn"]) =>
    unwrap(await typedApi.PUT("/api/engagement/desk/engagements/{engagement_id}/votes/{meeting_id}/note", { ...ofMeeting(id, meeting), body })),
  takeBack: (id: string, meeting: string) => storing(async () => unwrap(await typedApi.DELETE("/api/engagement/desk/engagements/{engagement_id}/votes/{meeting_id}/note", ofMeeting(id, meeting)))),
  against: async (id: string, meeting: string, body: S["AgainstBoardIn"]) =>
    unwrap(await typedApi.POST("/api/engagement/desk/engagements/{engagement_id}/votes/{meeting_id}/against-board", { ...ofMeeting(id, meeting), body })),
};

/** Runs one of `voteActions` and shows its answer. */
export function useVoteChange(id: string) {
  const cache = useQueryClient();
  const refresh = useRefresh();
  return useSend({
    mutationFn: (send: () => Promise<S["GoalVotes"]>) => send(),
    onSuccess: (votes) => { cache.setQueryData(votesKey(id), votes); refresh(votesKey(id)); },
  });
}

/** Answers with the id of the new engagement; `AlreadyOpen` when the company has one on the theme. */
export function useStart() {
  const refresh = useRefresh();
  return useSend({
    mutationFn: async (body: S["StartIn"]) => {
      const result = await typedApi.POST("/api/engagement/desk/engagements", { body });
      if (result.response.status === 409 && result.error && "engagement_id" in result.error) throw new AlreadyOpen(result.error.detail, result.error.engagement_id);
      return unwrap(result).engagement_id;
    },
    onSuccess: () => refresh(),
  });
}

export const downloadBrief = (id: string, format: "docx" | "pdf") =>
  downloadFile(`${API_BASE}/api/engagement/desk/engagements/${encodeURIComponent(id)}/brief?format=${format}`, `brief.${format}`);
