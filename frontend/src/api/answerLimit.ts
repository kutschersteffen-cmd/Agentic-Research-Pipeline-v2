/** How long a read may wait for the first byte of its answer. */
export const ANSWER_LIMIT_MS = 30_000;
const NO_ANSWER = "ARP did not answer";

/** Sends a GET with `send` and ends it with the error "ARP did not answer" when its answer has not begun after 30 seconds. Once the answer has
 * begun, its body may take as long as it needs. Event streams, files and writes do not go through here. */
export async function sendWithLimit(send: (signal: AbortSignal) => Promise<Response>, outer?: AbortSignal | null, limit = ANSWER_LIMIT_MS): Promise<Response> {
  const stop = new AbortController();
  outer?.addEventListener("abort", () => stop.abort(outer.reason), { once: true });
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => { stop.abort(); reject(new Error(NO_ANSWER)); }, limit);
  });
  try {
    return await Promise.race([send(stop.signal), late]);
  } finally {
    clearTimeout(timer);
  }
}

/** True for a request that is read once and then done: a GET that does not wait for an event stream. */
export const isRead = (method: string | undefined, accept?: string | null) => (method ?? "GET").toUpperCase() === "GET" && !accept?.includes("text/event-stream");
