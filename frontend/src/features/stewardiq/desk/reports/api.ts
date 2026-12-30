import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { API_BASE, downloadFile } from "../../../../api/client";
import { typedApi, unwrap } from "../../../../api/typedClient";
import type { S } from "../../../../types";
import { DESK, refreshOthers } from "../api";
import type { Format, Report } from "./reports";

const one = (report_id: string) => ({ params: { path: { report_id } } });
const keyOf = (id: string) => [...DESK, "reports", id];

export const useReports = () => useQuery({ queryKey: [...DESK, "reports"], queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports")) });
export const useReport = (id: string) =>
  useQuery({ queryKey: keyOf(id), queryFn: async () => unwrap(await typedApi.GET("/api/engagement/desk/reports/{report_id}", one(id))) });

export const send = {
  create: async (body: S["NewReport"]) => unwrap(await typedApi.POST("/api/engagement/desk/reports", { body })),
  change: async ({ id, version }: Report, body: Omit<S["ChangedReport"], "version" | "sections"> & { sections?: S["SectionText"][] }) =>
    unwrap(await typedApi.PUT("/api/engagement/desk/reports/{report_id}", { ...one(id), body: { sections: [], ...body, version } })),
  forReading: async ({ id, version }: Report) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/review", { ...one(id), body: { version } })),
  approval: async ({ id, version }: Report) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/approve", { ...one(id), body: { version } })),
  signature: async ({ id, version }: Report, signature: S["Signature"]) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/sign", { ...one(id), body: { ...signature, version } })),
  back: async ({ id }: Report, reason: string) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/send-back", { ...one(id), body: { reason } })),
  newVersion: async ({ id }: Report) => unwrap(await typedApi.POST("/api/engagement/desk/reports/{report_id}/new-version", one(id))),
};

/** Runs one of `send` and shows its answer. When it was refused, the page asks for what is stored now. */
export function useReportChange(id?: string) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (call: () => Promise<Report>) => call(),
    onSuccess: (report) => { cache.setQueryData(keyOf(report.id), report); void refreshOthers(cache, keyOf(report.id)); },
    onError: () => { if (id) void cache.invalidateQueries({ queryKey: keyOf(id) }); },
  });
}

/** Deletes a draft and leaves its page before anything asks for it again. */
export function useReportDelete({ id }: Report, leave: () => void) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrap(await typedApi.DELETE("/api/engagement/desk/reports/{report_id}", one(id))),
    onSuccess: () => { leave(); void refreshOthers(cache, keyOf(id)); },
  });
}

export const downloadReport = ({ id, title }: Report, format: Format) =>
  downloadFile(`${API_BASE}/api/engagement/desk/reports/${encodeURIComponent(id)}/file?format=${format}`, `${title}.${format}`);
