import { readTooLate } from "../lib/saveError";

/** How long a read may wait for the first byte of its answer. */
export const ANSWER_LIMIT_MS = 30_000;

/** Sends a GET with `send` and ends it with the error "ARP did not answer" when its answer has not begun after 30 seconds. Once the answer has
 * begun, its body may take as long as it needs. Event streams, files and writes do not go through here. */
export async function sendWithLimit(send: (signal: AbortSignal) => Promise<Response>, outer?: AbortSignal | null, limit = ANSWER_LIMIT_MS): Promise<Response> {
  const stop = new AbortController();
  const follow = () => stop.abort(outer?.reason);
  if (outer?.aborted) follow();
  else outer?.addEventListener("abort", follow, { once: true });
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => { reject(readTooLate()); stop.abort(); }, limit); // reject first: a real fetch rejects with the browser's own text the moment it is aborted
  });
  try {
    return await Promise.race([send(stop.signal), late]);
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener("abort", follow);
  }
}

/** True for a request that is read once and then done: a GET that does not wait for an event stream. */
export const isRead = (method: string | undefined, accept?: string | null) => (method ?? "GET").toUpperCase() === "GET" && !accept?.includes("text/event-stream");
