// A press whose storing request gets no answer (spec recheck-findings, slice 1).
import { act, fireEvent, screen } from "@testing-library/react";
import { expect, vi } from "vitest";

export const NO_ANSWER_YET = "No answer yet. It may have been saved. Reload to see.";
export const NOT_SAVED = "Could not be saved. Try again.";
export const never = () => new Promise<never>(() => undefined);

/** Answers the requests that are no reads and whose path matches in its own way, and leaves the others to the page's stand-in. Returns their paths. */
export function answerWrites(path: RegExp, answer: (path: string) => Promise<Response>): string[] {
  const sent: string[] = [];
  const others = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL(input instanceof Request ? input.url : String(input), "http://x");
    const method = init?.method ?? (input instanceof Request ? input.method : "GET");
    if (method === "GET" || !path.test(pathname)) return others(input, init);
    sent.push(pathname);
    return answer(pathname);
  });
  return sent;
}

export const stopClock = () => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
/** Lets a stopped clock run, once the answers that are under way have been read. */
export const seconds = (n: number) => act(async () => {
  for (let i = 0; i < 5; i++) await new Promise((done) => setImmediate(done));
  await vi.advanceTimersByTimeAsync(n * 1000);
  await vi.advanceTimersByTimeAsync(5); // TanStack Query tells the page in a timer of its own
});
export const alerts = () => screen.queryAllByRole("alert").map((line) => line.textContent);

/** Presses a button whose request nobody answers: nothing is said for 29 seconds; after 30 the text stands alone in its line and the button can be pressed again. */
export async function pressUnanswered(button: () => HTMLElement) {
  stopClock();
  try {
    fireEvent.click(button());
    await seconds(29);
    expect(alerts()).toEqual([]);
    await seconds(1);
  } finally {
    vi.useRealTimers();
  }
  expect(alerts()).toEqual([NO_ANSWER_YET]);
  expect((button() as HTMLButtonElement).disabled).toBe(false);
  expect(button().getAttribute("aria-busy")).not.toBe("true");
}
