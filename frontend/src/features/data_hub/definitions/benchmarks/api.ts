import { API_BASE, downloadFile } from "../../../../api/client";
import { typedApi, unwrap } from "../../../../api/typedClient";
import type { components } from "../../../../api/schema.gen";
import { storing } from "../../../../lib/storing";

type S = components["schemas"];
const path = (benchmark_id: string) => ({ params: { path: { benchmark_id } } });

export const listBenchmarks = async () => unwrap(await typedApi.GET("/api/benchmarks"));
export const createBenchmark = (name: string) => storing(async () => unwrap(await typedApi.POST("/api/benchmarks", { body: { name } })));
export const getBenchmark = async (id: string) => unwrap(await typedApi.GET("/api/benchmarks/{benchmark_id}", path(id)));
export const setSchema = (id: string, schema_id: string) =>
  storing(async () => unwrap(await typedApi.PATCH("/api/benchmarks/{benchmark_id}", { ...path(id), body: { schema_id } })));
export const setDraft = (id: string, draft_id: string) =>
  storing(async () => unwrap(await typedApi.PATCH("/api/benchmarks/{benchmark_id}", { ...path(id), body: { draft_id } })));
export const saveMapping = (id: string, rows: S["MappingIn"][]) =>
  storing(async () => unwrap(await typedApi.PUT("/api/benchmarks/{benchmark_id}/mapping", { ...path(id), body: { rows } })));
export const openInArgus = async (id: string, reporting_year: number) =>
  unwrap(await typedApi.POST("/api/benchmarks/{benchmark_id}/runs", { ...path(id), body: { reporting_year } }));
export const comparison = async (id: string, run_id?: string, period_end?: string) =>
  unwrap(await typedApi.GET("/api/benchmarks/{benchmark_id}/comparison", { params: { path: { benchmark_id: id }, query: { run_id, period_end } } }));
export const putClass = (id: string, body: S["ClassPut"]) =>
  storing(async () => unwrap(await typedApi.PUT("/api/benchmarks/{benchmark_id}/classes", { ...path(id), body })));

export interface Upload { provider: string; providerName: string; periodEnd: string; file: File }
export const uploadSource = async (id: string, u: Upload) => {
  const form = new FormData();
  form.append("file", u.file);
  form.append("provider", u.provider);
  if (u.provider === "other") form.append("provider_name", u.providerName);
  if (u.periodEnd) form.append("period_end", u.periodEnd);
  return unwrap(await typedApi.POST("/api/benchmarks/{benchmark_id}/source", { ...path(id), body: { file: "", provider: u.provider }, bodySerializer: () => form }));
};

export const TEMPLATE_URL = `${API_BASE}/api/benchmarks/template.csv`;
export const downloadTemplate = () => downloadFile(TEMPLATE_URL, "benchmark-template.csv");
export const downloadComparison = (id: string, run_id: string, period_end: string) =>
  downloadFile(`${API_BASE}/api/benchmarks/${encodeURIComponent(id)}/comparison.csv?run_id=${encodeURIComponent(run_id)}&period_end=${encodeURIComponent(period_end)}`, "comparison.csv");
