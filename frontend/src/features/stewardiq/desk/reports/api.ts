import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSend } from "../../../../lib/useSend";
import { API_BASE, downloadFile } from "../../../../api/client";
import { typedApi, unwrap } from "../../../../api/typedClient";
import type { S } from "../../../../types";
import { DESK, refreshOthers } from "../api";
import type { Picture } from "./charts";
import type { DocumentKind, Format, Report } from "./reports";
import { storing } from "../../../../lib/storing";

const POLL_MS = 2000; // while ARP writes
const one = (report_id: string) => ({ params: { path: { report_id } } });
const keyOf = (id: string) => [...DESK, "reports", id];

export const useReports = () => useQuery({ queryKey: [...DESK, "reports"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports")) });
export const useReport = (id: string) =>
  useQuery({
    queryKey: keyOf(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports/{report_id}", one(id))),
    refetchInterval: ({ state: { data } }) => (data?.code?.drafting ? POLL_MS : false),
  });

export const send = {
  create: async (body: S["NewReport"]) => unwrap(await typedApi.POST("/api/engagement/desk/reports", { body })),
  change: ({ id, version }: Report, body: Omit<S["ChangedReport"], "version" | "sections"> & { sections?: S["SectionText"][] }) =>
    storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/reports/{report_id}", { ...one(id), body: { sections: [], ...body, version } }))),
  forReading: ({ id, version }: Report, pictures: Picture[]) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/review", { ...one(id), body: { version, pictures } }))),
  approval: ({ id, version }: Report) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/approve", { ...one(id), body: { version } }))),
  signature: async ({ id, version }: Report, signature: S["Signature"]) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/sign", { ...one(id), body: { ...signature, version } })),
  draft: async ({ id, version }: Report) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/draft", { ...one(id), body: { version } })),
  stop: ({ id }: Report) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/draft/stop", one(id)))),
  check: async ({ id, version }: Report) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/check", { ...one(id), body: { version } })),
  decide: ({ id, version }: Report, notes: { use?: string[]; keep?: string[] }) =>
    storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/notes", { ...one(id), body: { use: [], keep: [], ...notes, version } }))),
  back: ({ id }: Report, reason: string) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/send-back", { ...one(id), body: { reason } }))),
  newVersion: ({ id }: Report) => storing(async () => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/new-version", one(id)))),
};

/** Runs one of `send` and shows its answer. When it was refused, the page asks for what is stored now. */
export function useReportChange(id?: string) {
  const cache = useQueryClient();
  return useSend({
    mutationFn: (call: () => Promise<Report>) => call(),
    onSuccess: (report) => { cache.setQueryData(keyOf(report.id), report); void refreshOthers(cache, keyOf(report.id)); },
    onError: () => { if (id) void cache.invalidateQueries({ queryKey: keyOf(id) }); },
  });
}

/** Deletes a draft and leaves its page before anything asks for it again. */
export function useReportDelete({ id }: Report, leave: () => void) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: () => storing(async () => unwrap(await typedApi.DELETE("/api/engagement/desk/reports/{report_id}", one(id)))),
    onSuccess: () => { leave(); void refreshOthers(cache, keyOf(id)); },
  });
}

const WORDS = [...DESK, "report-words"];
export const useReportWords = () => useQuery({ queryKey: WORDS, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/report-words")) });
export function useWordsChange() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (words: string[]) => storing(async () => unwrap(await typedApi.PUT("/api/engagement/desk/report-words", { body: { words } }))),
    onSuccess: (stored) => { cache.setQueryData(WORDS, stored); void refreshOthers(cache, WORDS); }, // the notes of every draft follow the list
  });
}

const DOCUMENTS = [...DESK, "report-documents"];
export const useReportDocuments = () => useQuery({ queryKey: DOCUMENTS, queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/report-documents")) });
export type NewDocument = { file: File; kind: DocumentKind; day: string };
/** Adds or removes a reference document and reads the list again. */
export function useDocumentChange() {
  const cache = useQueryClient();
  const onSuccess = () => { void refreshOthers(cache, DOCUMENTS); return cache.invalidateQueries({ queryKey: DOCUMENTS }); }; // the notes compare with the documents
  const add = useMutation({
    mutationFn: async ({ file, ...said }: NewDocument) => {
      const form = new FormData();
      form.append("file", file);
      for (const [name, value] of Object.entries(said)) form.append(name, value);
      return unwrap(await typedApi.POST("/api/engagement/desk/report-documents", { body: { file: "", ...said }, bodySerializer: () => form }));
    }, onSuccess,
  });
  const remove = useMutation({ mutationFn: (document_id: string) => storing(async () => unwrap(await typedApi.DELETE("/api/engagement/desk/report-documents/{document_id}", { params: { path: { document_id } } }))), onSuccess });
  return { add, remove };
}

/** The charts of a report as they were read; null while they load, nothing for a draft. */
export function useReportPictures({ id, state, code }: Report) {
  const sent = state !== "draft" && !!code?.charts.length;
  const found = useQuery({ queryKey: [...keyOf(id), "pictures", state], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports/{report_id}/pictures", one(id))), enabled: sent });
  return { kept: sent ? (found.data ?? null) : undefined, failed: found.isError, retry: () => void found.refetch() };
}

/** `pictures`: the charts of a draft, which only the browser can draw. */
export function downloadReport({ id, title }: Report, format: Format, pictures: Picture[]) {
  const file = `${API_BASE}/api/engagement/desk/reports/${encodeURIComponent(id)}/file`;
  return pictures.length ? downloadFile(file, `${title}.${format}`, { format, pictures }) : downloadFile(`${file}?format=${format}`, `${title}.${format}`);
}

export type Slide = S["ReportSlide"];
export type Audience = "board" | "clients";
/** What each slide says. The version stands in the key: the slides follow every change of the report. */
export const useReportSlides = ({ id, version }: Report, audience: Audience) =>
  useQuery({
    queryKey: [...keyOf(id), "slides", version, audience],
    queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports/{report_id}/slides", { params: { path: { report_id: id }, query: { for: audience } } })).slides,
  });
export const downloadSlides = ({ id, title }: Report, audience: Audience, pictures: Picture[]) =>
  downloadFile(`${API_BASE}/api/engagement/desk/reports/${encodeURIComponent(id)}/slides?for=${audience}`, `${title}.pptx`, { pictures });
