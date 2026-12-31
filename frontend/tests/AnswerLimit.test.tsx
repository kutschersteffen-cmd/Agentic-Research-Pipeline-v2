// Spec six-severe-ux-findings, slice 4: a read that gets no answer ends after 30 seconds; files, event streams and writes never do.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, fetchFile } from "../src/api/client";
import { sendWithLimit } from "../src/api/answerLimit";

const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
/** A fetch that never answers; `calls` records what was asked. */
function silent() {
  const calls: { method: string; url: string }[] = [];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    calls.push({ method: request.method, url: request.url });
    return new Promise<Response>(() => {});
  }));
  return calls;
}
const settle = (promise: Promise<unknown>) => { const state = { value: "waiting" as string }; promise.then(() => { state.value = "answered"; }, (e: Error) => { state.value = e.message; }); return state; };

beforeEach(() => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }));
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("a read", () => {
  it("waits 29 seconds, then ends with 'ARP did not answer' at 30 (AC-35)", async () => {
    silent();
    const state = settle(api.getDeskChat(1));
    await vi.advanceTimersByTimeAsync(29_000);
    expect(state.value).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1_000);
    expect(state.value).toBe("ARP did not answer");
  });

  it("ends a read of the typed client the same way", async () => {
    silent();
    const state = settle(api.getMe());
    await vi.advanceTimersByTimeAsync(30_000);
    expect(state.value).toBe("ARP did not answer");
  });

  it("returns a body that ends long after its answer began (AC-36)", async () => {
    let finish!: (text: string) => void;
    const body = new ReadableStream<Uint8Array>({ start(controller) { finish = (text) => { controller.enqueue(new TextEncoder().encode(text)); controller.close(); }; } });
    vi.stubGlobal("fetch", vi.fn(async () => { await new Promise((r) => setTimeout(r, 29_000)); return new Response(body, { status: 200, headers: { "Content-Type": "application/json" } }); }));
    const read = api.getDeskChat(1);
    const state = settle(read);
    await vi.advanceTimersByTimeAsync(29_000);
    await vi.advanceTimersByTimeAsync(11_000); // 40 s in total
    expect(state.value).toBe("waiting"); // the answer began; its body is still coming
    finish('{"id": 1}');
    await expect(read).resolves.toEqual({ id: 1 });
  });

  it("does not end a file, an event stream or a write (AC-37)", async () => {
    const calls = silent();
    const file = settle(fetchFile("http://localhost:8000/api/some/file"));
    const stream = settle(api.deskTurnEvents(7, () => {}, new AbortController().signal));
    const write = settle(api.createDeskChat());
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls.map((c) => c.method)).toEqual(["GET", "GET", "POST"]);
    expect([file.value, stream.value, write.value]).toEqual(["waiting", "waiting", "waiting"]);
  });

  it("keeps the abort of the caller", async () => {
    const stop = new AbortController();
    const seen = sendWithLimit((signal) => new Promise<Response>((_, reject) => signal.addEventListener("abort", () => reject(new Error("stopped")))), stop.signal);
    const state = settle(seen);
    stop.abort();
    await vi.advanceTimersByTimeAsync(0);
    expect(state.value).toBe("stopped");
  });

  it("answers at once when the answer comes in time", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer({ id: 3 })));
    await expect(api.getDeskChat(3)).resolves.toEqual({ id: 3 });
  });
});
