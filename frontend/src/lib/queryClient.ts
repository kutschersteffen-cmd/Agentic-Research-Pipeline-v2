import { QueryClient } from "@tanstack/react-query";

export const queryKeys = {
  waiting: ["waiting"] as const,
  recentRuns: ["runs", "recent"] as const,
  deskChats: ["desk", "chats"] as const,
  deskCompanies: (q: string) => ["desk", "companies", q] as const,
  deskChat: (chatId: number) => ["desk", "chat", chatId] as const,
  deskTurn: (turnId: number) => ["desk", "turn", turnId] as const,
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
