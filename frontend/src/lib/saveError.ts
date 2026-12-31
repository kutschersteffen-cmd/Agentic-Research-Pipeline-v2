/** A connection that fails later than this after the press may have delivered the save. */
const QUICK_MS = 5000;

export const COULD_NOT_SAVE = "Could not be saved. Your text is still here. Try again.";

/** What a person reads when a request got no answer, and when ARP answered with an error that has no text. */
export const NO_ANSWER = "ARP did not answer";
const SERVER_PROBLEM = "The server had a problem";

/** What the API client puts on the errors it throws: the status, whether the body had a text in `detail` (`answered`) or in `detail.message` (`objectText`),
 * for a connection that failed after how long, and `unread` for a read that waited 30 seconds. */
type Tagged = Error & { status?: number; answered?: boolean; objectText?: boolean; afterMs?: number; unread?: boolean };

/** Turns a failed connection (the browser's own error) into plain words, with the time it took to fail. A request that the app ended itself passes. */
export function afterTime(error: unknown, started: number): unknown {
  return error instanceof TypeError ? Object.assign(new Error(NO_ANSWER, { cause: error }), { afterMs: Date.now() - started }) : error;
}
export const readTooLate = (): Error => Object.assign(new Error(NO_ANSWER), { unread: true });
export const unread = (error: unknown): boolean => !!(error as Tagged | null)?.unread;

/** Whether a body is JSON with a text in `detail`: what ARP itself answers with. */
export const hasDetail = (body: unknown): boolean => {
  const detail = body && typeof body === "object" ? (body as { detail?: unknown }).detail : undefined;
  return Array.isArray(detail) || (typeof detail === "string" && detail !== "");
};

/** Whether a body is JSON with a text in `detail.message`. */
const hasObjectText = (body: unknown): boolean => {
  const detail = body && typeof body === "object" ? (body as { detail?: { message?: unknown } | null }).detail : undefined;
  return typeof detail?.message === "string" && detail.message !== "";
};
export const hasMessage = (error: unknown): boolean => !!(error as Tagged | null)?.objectText;

/** The error for an answer of 400 or above: `text` is what its body or its status line says, replaced by plain words for a problem of the server that has no text. */
export function answerError(status: number, body: unknown, text: string): Error & { status: number } {
  const answered = hasDetail(body);
  const objectText = hasObjectText(body);
  const shown = status >= 500 && !answered && !objectText ? SERVER_PROBLEM : text;
  return Object.assign(new Error(`${status}: ${shown}`), { status, answered, objectText });
}

/** How a failed save reads: `none` when ARP gave no answer (no connection at once, a page that is no JSON, any 4xx or 5xx without a text), `late` when it may have arrived (a connection
 * that broke after 5 seconds, a 504), null for an answer with its own text and for any other error. */
export function saveFailure(error: unknown): "none" | "late" | null {
  const e = error as Tagged | null;
  if (!e || typeof e !== "object") return null;
  if (e.afterMs !== undefined) return e.afterMs > QUICK_MS ? "late" : "none";
  if (e.status === undefined || e.answered || e.status < 400) return null;
  return e.status === 504 ? "late" : "none";
}
