// S8-05 (21 Dec review): a run that stops being live invalidates ["run", id]; the Trace tab's calls must be under that key.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CallTrace } from "../src/components/TraceLines";
import { api } from "../src/api/client";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("reads a run's calls again when that run's queries are invalidated", async () => {
  const getCalls = vi.spyOn(api, "getRunCalls").mockResolvedValue([] as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><CallTrace runId="r1" /></QueryClientProvider>);
  await waitFor(() => expect(getCalls).toHaveBeenCalledTimes(1));
  await client.invalidateQueries({ queryKey: ["run", "r1"] });
  await waitFor(() => expect(getCalls).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("alert")).toBeNull();
});
