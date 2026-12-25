/** Removing a company from a long study takes the server seconds (it answers with the whole study, and the confirmation is cleared and
 * set again). The page shows the removal at once and these go to the server one after the other, kept here and not in a page, so that
 * leaving the page does not lose them and coming back reads the study only after they are through. */
const queues = new Map<string, Promise<unknown>>();
const waiting = new Map<string, number>();

/** Resolves when every removal queued for the study is through, whether they worked or not. */
export const removalsSettled = (flowId: string): Promise<unknown> => queues.get(flowId) ?? Promise.resolve();

/** Removals of the study not yet answered. */
export const removalsWaiting = (flowId: string) => waiting.get(flowId) ?? 0;

/** Runs `work` after the removals queued before it; the answer is its own. */
export function queueRemoval<T>(flowId: string, work: () => Promise<T>): Promise<T> {
  waiting.set(flowId, removalsWaiting(flowId) + 1);
  const run = removalsSettled(flowId).then(work).finally(() => {
    const left = removalsWaiting(flowId) - 1;
    if (left > 0) waiting.set(flowId, left);
    else {
      waiting.delete(flowId);
      queues.delete(flowId);
    }
  });
  queues.set(flowId, run.catch(() => undefined));
  return run;
}

// a reload or a closed tab ends removals that the server has not seen yet: the browser asks first
if (typeof window !== "undefined") window.addEventListener("beforeunload", (e) => { if (waiting.size > 0) e.preventDefault(); });
