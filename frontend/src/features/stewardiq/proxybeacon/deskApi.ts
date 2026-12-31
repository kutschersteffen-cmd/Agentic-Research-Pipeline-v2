import { API_BASE, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { S } from "../../../types";
import { storing } from "../../../lib/storing";

// Proxy Desk, slice 3 routes (spec proxy-desk-rules-builder): filings, the meeting page's figures, the memo, the log and the CSV.

export type MeetingProfile = S["MeetingProfile"];
export type LaterFiling = S["LaterFiling"];
export type FilingsLog = S["FilingsLog"];
export type VoteLogEntry = S["VoteLogEntry"];
export type Committee = S["Committee"];
export type CommitteeIn = S["CommitteeIn"];

export const deskKeys = {
  profile: (id: string) => ["stewardiq", "vote", "profile", id] as const,
  memo: (id: string, version: number | null) => ["stewardiq", "vote", "profile", id, "memo", version] as const,
  filings: ["stewardiq", "vote", "filings"] as const,
  log: (company: string) => ["stewardiq", "vote", "log", company] as const,
  committees: (id: string) => ["stewardiq", "vote", "committees", id] as const,
};

const V = "/api/stewardship/voting";
const meeting = (meeting_id: string) => ({ path: { meeting_id } });

export const deskApi = {
  committees: (id: string) => typedApi.GET(`${V}/meetings/{meeting_id}/committees`, { params: meeting(id) }).then((r) => unwrap(r).committees),
  putCommittees: (id: string, committees: CommitteeIn[]) => storing(() => typedApi.PUT(`${V}/meetings/{meeting_id}/committees`, { params: meeting(id), body: { committees } }).then((r) => unwrap(r).committees)),
  profile: (id: string) => typedApi.GET(`${V}/meetings/{meeting_id}/profile`, { params: meeting(id) }).then((r) => unwrap(r)),
  memo: (id: string, version: number | null) =>
    typedApi.GET(`${V}/meetings/{meeting_id}/memo`, { params: { ...meeting(id), query: version === null ? {} : { version } } }).then((r) => unwrap(r).text),
  memoFile: (id: string, version: number | null, format: "docx" | "pdf") =>
    downloadFile(`${API_BASE}${V}/meetings/${encodeURIComponent(id)}/memo/file?format=${format}${version === null ? "" : `&version=${version}`}`, `proxy research memo.${format}`),
  /** The loads that run or failed. */
  activeFilings: () => typedApi.GET(`${V}/filings`, { params: { query: { status: "active" } } }).then((r) => unwrap(r)),
  loadFilings: (body: { ticker?: string; meeting_id?: string }) => typedApi.POST(`${V}/filings/load`, { body }).then((r) => unwrap(r)),
  laterFilings: (id: string) => typedApi.POST(`${V}/meetings/{meeting_id}/later-filings`, { params: meeting(id) }).then((r) => unwrap(r).filings),
  checkLater: (id: string, accession: string, checked: boolean) =>
    storing(() => typedApi.PUT(`${V}/meetings/{meeting_id}/later-filings/{accession}`, { params: { path: { meeting_id: id, accession } }, body: { checked } }).then((r) => unwrap(r))),
  log: (company: string, before: string | null) =>
    typedApi.GET(`${V}/log`, { params: { query: { ...(company ? { company } : {}), limit: 100, ...(before ? { before } : {}) } } }).then((r) => unwrap(r)),
  csv: async (): Promise<string> => unwrap(await typedApi.GET(`${V}/recommendations.csv`, { parseAs: "text" })),
};
