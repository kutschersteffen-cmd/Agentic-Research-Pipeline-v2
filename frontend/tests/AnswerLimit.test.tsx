// Spec six-severe-ux-findings, slice 4: a read that gets no answer ends after 30 seconds; files, event streams and writes never do.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api, fetchFile } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { sendWithLimit } from "../src/api/answerLimit";

const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
/** A fetch that never answers; like the browser's, it rejects with its own text the moment its signal is aborted. `calls` records what was asked. */
function silent() {
  const calls: { method: string; url: string }[] = [];
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    calls.push({ method: request.method, url: request.url });
    return new Promise<Response>((_, reject) => {
      const signal = request.signal;
      signal.addEventListener("abort", () => reject(new DOMException("signal is aborted without reason", "AbortError")), { once: true });
    });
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

describe("a page with data", () => {
  it("keeps its data when the read in the background gets no answer (AC-39)", async () => {
    let first = true;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (first) { first = false; return Promise.resolve(answer({ id: 1 })); }
      const signal = new Request(input, init).signal;
      return new Promise<Response>((_, reject) => signal.addEventListener("abort", () => reject(new DOMException("signal is aborted without reason", "AbortError"))));
    }));
    const client = createQueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    const { result } = renderHook(() => { const q = useQuery({ queryKey: ["chat"], queryFn: () => api.getDeskChat(1) }); return { data: q.data, isError: q.isError, error: q.error, refetch: q.refetch }; }, { wrapper }); // reads every field, so the hook follows each change
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(result.current.data).toEqual({ id: 1 });
    await act(async () => { void result.current.refetch(); await vi.advanceTimersByTimeAsync(1); });
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(result.current.isError).toBe(true);
    expect((result.current.error as Error).message).toBe("ARP did not answer");
    expect(result.current.data).toEqual({ id: 1 }); // what the page showed stays on it
  });
});
