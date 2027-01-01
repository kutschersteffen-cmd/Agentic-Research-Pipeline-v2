import { ANSWER_LIMIT_MS } from "../api/answerLimit";
import { hasMessage, saveFailure, unread } from "./saveError";

export const NO_ANSWER_YET = "No answer yet. It may have been saved. Reload to see.";
export const NOT_SAVED = "Could not be saved. Try again.";

/** A press that got no answer of ARP. Its message is one of the two texts above and stands alone in its line; whatever sends several requests ends here. */
export class Unanswered extends Error {}
export const isUnanswered = (error: unknown): error is Unanswered => error instanceof Unanswered;

/** Sends the one storing request of a press outside the desk forms (those have `SaveFailed`): a decision, a setting, a small edit. After 30 seconds
 * without an answer it fails with "No answer yet"; the request is not broken off, and an answer that comes later is dropped. An answer with a
 * text of its own passes unchanged. Not for work that takes longer by itself: files, models, runs, calculations, searches. */
export async function storing<T>(send: () => Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Unanswered(NO_ANSWER_YET)), ANSWER_LIMIT_MS); });
  try {
    return await Promise.race([send(), late]);
  } catch (error) {
    const failure = hasMessage(error) ? null : saveFailure(error);
    throw failure ? new Unanswered(failure === "late" ? NO_ANSWER_YET : NOT_SAVED) : error;
  } finally {
    clearTimeout(timer);
  }
}

/** What a press needs before its storing request (a read, an evaluation). Without an answer nothing was sent, so nothing can have been saved. */
export async function readFirst<T>(read: () => Promise<T>): Promise<T> {
  try {
    return await read();
  } catch (error) {
    throw unread(error) || (saveFailure(error) && !hasMessage(error)) ? new Unanswered(NOT_SAVED) : error;
  }
}

/** The line for a press that failed: `words` around ARP's own text, or one of the two texts above alone. */
export const failedLine = (error: unknown, words: (error: Error) => string): string => (isUnanswered(error) ? error.message : words(error as Error));

/** The failure of several presses that share one line: only the press sent last speaks, so the next press clears the line. */
export const lastError = (...presses: { error: Error | null; submittedAt: number }[]): Error | null =>
  presses.reduce((last, press) => (press.submittedAt > last.submittedAt ? press : last)).error;

/** For `onSettled`: what reads the page again. A press that failed says so at once, without waiting for these reads. */
export const afterwards = (error: Error | null, reads: Promise<unknown>) => (error ? undefined : reads);
