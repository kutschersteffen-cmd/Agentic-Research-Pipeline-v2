import { QueryClient } from "@tanstack/react-query";

export const queryKeys = {
  waiting: ["waiting"] as const,
  inbox: ["inbox"] as const, // the task lists, each task and part, and what was decided
  allRuns: ["runs", "all"] as const,
  reviewItems: ["review", "items"] as const,
  reviewSummary: ["review", "summary"] as const,
  turnThreads: ["agent", "lists", "turn-threads"] as const,
  agentLists: ["agent", "lists"] as const, // every list of the Agent page's left pane
  agentPlan: (id: string) => ["agent", "plan", id] as const,
  exploration: (id: string) => ["agent", "exploration", id] as const,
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
