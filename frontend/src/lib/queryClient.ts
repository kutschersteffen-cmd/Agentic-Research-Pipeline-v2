import { QueryClient } from "@tanstack/react-query";

export const queryKeys = {
  waiting: ["waiting"] as const,
  allRuns: ["runs", "all"] as const,
  reviewItems: ["review", "items"] as const,
  reviewSummary: ["review", "summary"] as const,
  ratings: ["ratings", "list"] as const,
  turnThreads: ["agent", "turn-threads"] as const,
  simulatedSchema: ["climate", "simulated-schema"] as const,
  runProgress: (runId: string) => ["run", runId, "progress"] as const,
};

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        refetchOnWindowFocus: false,
        staleTime: 0,
      },
    },
  });
}
