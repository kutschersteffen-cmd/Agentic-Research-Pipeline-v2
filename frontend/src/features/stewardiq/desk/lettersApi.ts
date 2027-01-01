import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../lib/useSend";
import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { queryKeys } from "../../../lib/queryClient";
import type { S } from "../../../types";
import { DESK, refreshOthers } from "./api";
import { withChanged, type Campaign, type Draft, type LetterChange } from "./letters";
import { storing, afterwards } from "../../../lib/storing";

// --- one letter on an engagement ---

const draftsKey = (engagementId: string) => [...DESK, "drafts", engagementId];
const draft = (draft_id: string) => ({ params: { path: { draft_id } } });

export const useDrafts = (engagementId: string) =>
  useQuery({
    queryKey: draftsKey(engagementId),
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/drafts", { params: { query: { issue_id: engagementId } } })).drafts as Draft[],
  });

/** Every letter of every engagement. */
export const useAllDrafts = () =>
  useQuery({ queryKey: [...DESK, "drafts", "all"], queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/drafts", { params: { query: {} } })).drafts as Draft[] });

/** What a person does to one letter. */
export const drafts = {
  create: async (body: S["CreateDraftRequest"]) => unwrap(await typedApi.POST("/api/stewardship/drafts", { body })),
  edit: async (id: string, body: S["UpdateDraftRequest"]) => unwrap(await typedApi.PUT("/api/stewardship/drafts/{draft_id}", { ...draft(id), body })),
  legalCheck: (id: string, body: S["LegalCheckRequest"]) => storing(async () => unwrap(await typedApi.POST("/api/stewardship/drafts/{draft_id}/legal-check", { ...draft(id), body }))),
  approve: (id: string, version: number, note: string) => storing(async () => unwrap(await typedApi.POST("/api/stewardship/drafts/{draft_id}/approve", { ...draft(id), body: { version, note } }))),
  sendBack: (id: string, reason: string) => storing(async () => unwrap(await typedApi.POST("/api/stewardship/drafts/{draft_id}/send-back", { ...draft(id), body: { reason } }))),
  sent: (id: string, sent_on: string) => storing(async () => unwrap(await typedApi.POST("/api/stewardship/drafts/{draft_id}/sent", { ...draft(id), body: { sent_on } }))),
};

/** Runs one of `drafts`. Afterwards the letter and everything that shows it ask again, before the page goes on. */
export function useDraftChange() {
  const cache = useQueryClient();
  return useSend({
    mutationFn: (send: () => Promise<unknown>) => send(),
    onSettled: (_, error) => {
      void cache.invalidateQueries({ queryKey: queryKeys.waiting });
      return afterwards(error, refreshOthers(cache));
    },
  });
}

export const downloadDraft = (id: string, format: string) => downloadFile(`${API_BASE}/api/stewardship/drafts/${encodeURIComponent(id)}/file?format=${format}`, `letter.${format}`);

// --- letters to many companies ---

const campaignKey = (id: string) => [...DESK, "campaign", id];
const at = (campaign_id: string) => ({ params: { path: { campaign_id } } });

export const useCampaigns = () =>
  useQuery({ queryKey: [...DESK, "campaigns"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/campaigns")).campaigns });
export const useCampaign = (id: string) =>
  useQuery({ queryKey: campaignKey(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/campaigns/{campaign_id}", at(id))) });

/** The words of one letter, which the campaign leaves out. They change with its version; until the new ones are here the old ones stay. */
export const useLetterText = (campaign: Campaign, company: string | null) =>
  useQuery({
    queryKey: [...campaignKey(campaign.id), "text", company, campaign.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/campaigns/{campaign_id}/letters/{company_uuid}", { params: { path: { campaign_id: campaign.id, company_uuid: company! } } })).text,
    enabled: company !== null,
    placeholderData: keepPreviousData,
  });

const change = (campaign_id: string) => ({ params: { path: { campaign_id }, query: { changed_only: true } } });
/** What a person does to the letters; every answer is the campaign as it is now, with only the letters that can have changed. */
export const campaigns = {
  edit: (id: string, body: Pick<S["EditCampaign"], "version"> & Partial<S["EditCampaign"]>) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/campaigns/{campaign_id}", { ...change(id), body: body as S["EditCampaign"] }))),
  letters: (id: string, version: number, letters: LetterChange[]) => campaigns.edit(id, { version, letters: letters as S["LetterIn"][] }),
  legalCheck: (id: string, body: S["CompanyLegalCheck"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/legal-check", { ...change(id), body }))),
  review: (id: string, version: number) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/review", { ...change(id), body: { version } }))),
  read: (id: string, version: number, part: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/read", { ...change(id), body: { version, parts: [part] } }))),
  approve: (id: string, version: number) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/approve", { ...change(id), body: { version } }))),
  sendBack: (id: string, reason: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/send-back", { ...change(id), body: { reason } }))),
  sent: (id: string, sent_on: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/sent", { ...change(id), body: { sent_on } }))),
  reply: (id: string, body: S["ReplyIn"]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/reply", { ...change(id), body }))),
};

/** Runs one of `campaigns`. Changes wait for each other, so that each goes out with the version the one before it left. */
export function useCampaignChange(id: string) {
  const cache = useQueryClient();
  const key = campaignKey(id);
  return useMutation({
    scope: { id: key.join() },
    mutationFn: (send: (version: number) => Promise<Campaign>) => send(cache.getQueryData<Campaign>(key)!.version),
    onSuccess: async (answer) => {
      const seen = cache.getQueryData<Campaign>(key);
      if (seen && answer.version === seen.version + 1) cache.setQueryData(key, withChanged(seen, answer));
      else await cache.invalidateQueries({ queryKey: key }); // somebody else changed letters in between
      void cache.invalidateQueries({ queryKey: queryKeys.waiting });
      void refreshOthers(cache, key);
    },
    onError: () => void cache.invalidateQueries({ queryKey: key }),
  });
}

/** Answers with the id of the new campaign. */
export function useNewCampaign() {
  const cache = useQueryClient();
  return useSend({ mutationFn: (send: () => Promise<S["CampaignStarted"]>) => send(), onSuccess: () => refreshOthers(cache) });
}
export const newCampaign = async (body: S["NewCampaign"]) => unwrap(await typedApi.POST("/api/engagement/desk/campaigns", { body }));
export const remind = (id: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/campaigns/{campaign_id}/remind", at(id))));

export const downloadCampaign = (id: string, format: string, each: boolean) =>
  downloadFile(`${API_BASE}/api/engagement/desk/campaigns/${encodeURIComponent(id)}/file?format=${format}&each=${each}`, `letters.${each && format !== "xlsx" ? "zip" : format}`);
