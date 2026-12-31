import createClient, { type Middleware } from "openapi-fetch";
import { clearToken, getToken } from "../lib/auth";
import { formatValidationErrors } from "../lib/apiError";
import { plainDetail } from "../lib/setupErrors";
import { isRead, sendWithLimit } from "./answerLimit";
import { afterTime, hasDetail } from "../lib/saveError";
import type { paths } from "./schema.gen";

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

const authMiddleware: Middleware = {
  onRequest({ request }) {
    const token = getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    return request;
  },
  onResponse({ response }) {
    if (response.status === 401) clearToken();
    return response;
  },
};

function resolveBaseUrl(baseUrl: string): string {
  if (!/^https?:\/\//i.test(baseUrl) && typeof window !== "undefined" && /^https?:\/\//i.test(window.location?.href ?? "")) {
    return new URL(baseUrl || "/", window.location.href).href.replace(/\/$/, "");
  }
  return baseUrl;
}

/** A write: a connection that fails is marked with the time it took, for the words of a save that failed. */
const sent = (req: Request) => { const started = Date.now(); return globalThis.fetch(req).catch((e: unknown) => { throw afterTime(e, started); }); };

export function createTypedClient(baseUrl = DEFAULT_API_BASE) {
  const client = createClient<paths>({ baseUrl: resolveBaseUrl(baseUrl), fetch: (req) => (isRead(req.method, req.headers.get("accept")) ? sendWithLimit((signal) => globalThis.fetch(req, { signal }), req.signal) : sent(req)) });
  client.use(authMiddleware);
  return client;
}

export const typedApi = createTypedClient();

function formatErrorBody(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (Array.isArray(detail)) return formatValidationErrors(detail);
    if (typeof detail === "string") return detail || fallback;
    return JSON.stringify(detail ?? error);
  }
  if (typeof error === "string") return error || fallback;
  if (error !== undefined && error !== null) return JSON.stringify(error);
  return fallback;
}

/** Unwrap an openapi-fetch result or throw an Error formatted identically to client.ts. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (!result.response.ok || result.error !== undefined) {
    const detail = formatErrorBody(result.error, result.response.statusText);
    throw Object.assign(new Error(`${result.response.status}: ${plainDetail(detail)}`), { status: result.response.status, answered: hasDetail(result.error) });
  }
  return result.data as T;
}
