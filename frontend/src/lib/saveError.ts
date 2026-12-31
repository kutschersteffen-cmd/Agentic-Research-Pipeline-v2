/** A connection that fails later than this after the press may have delivered the save. */
const QUICK_MS = 5000;

export const COULD_NOT_SAVE = "Could not be saved. Your text is still here. Try again.";

/** What the API client puts on the errors it throws: the status and whether the body had a text in `detail`, and for a connection that failed, after how long. */
type Tagged = Error & { status?: number; answered?: boolean; afterMs?: number };

/** Marks a failed connection (the browser's own error) with the time it took to fail. */
export function afterTime(error: unknown, started: number): unknown {
  return error instanceof TypeError ? Object.assign(error, { afterMs: Date.now() - started }) : error;
}

/** Whether a body is JSON with a text in `detail`: what ARP itself answers with. */
export const hasDetail = (body: unknown): boolean => {
  const detail = body && typeof body === "object" ? (body as { detail?: unknown }).detail : undefined;
  return Array.isArray(detail) || (typeof detail === "string" && detail !== "");
};

/** How a failed save reads: `none` when ARP gave no answer (no connection at once, a page that is no JSON, any 4xx or 5xx without a text), `late` when it may have arrived (a connection
 * that broke after 5 seconds, a 504), null for an answer with its own text and for any other error. */
export function saveFailure(error: unknown): "none" | "late" | null {
  const e = error as Tagged | null;
  if (!e || typeof e !== "object") return null;
  if (e.afterMs !== undefined) return e.afterMs > QUICK_MS ? "late" : "none";
  if (e.status === undefined || e.answered || e.status < 400) return null;
  return e.status === 504 ? "late" : "none";
}
