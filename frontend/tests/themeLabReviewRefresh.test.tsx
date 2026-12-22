import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { useThemeReview } from "../src/lib/useThemeReview";

// A review decision must reach Step 4 and Research, which read the run's results (review finding S3-08).

vi.mock("../src/api/client", () => ({
  api: {
    getThemeReviewQueue: vi.fn().mockResolvedValue({ pending: [], decided: [] }),
    submitThemeReview: vi.fn().mockResolvedValue({}),
  },
}));

describe("deciding a review item", () => {
  it("reads the run's results again, so Step 4 shows the decided tier", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const results = vi.fn().mockResolvedValue({ results: [] });
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    await client.fetchQuery({ queryKey: ["rd-lab-theme-results", "r1"], queryFn: results, staleTime: Infinity });
    const { result } = renderHook(() => useThemeReview("r1", () => {}), { wrapper });
    await waitFor(() => expect(api.getThemeReviewQueue).toHaveBeenCalled());
    await act(async () => {
      result.current.decide("c1:a1", "reject", "wrong");
    });
    await waitFor(() => expect(client.getQueryState(["rd-lab-theme-results", "r1"])?.isInvalidated).toBe(true));
  });
});
