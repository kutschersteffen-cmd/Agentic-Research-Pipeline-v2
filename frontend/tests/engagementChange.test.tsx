import { expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import { useEngagementChange } from "../src/features/stewardiq/desk/engagementApi";

type Send = Parameters<ReturnType<typeof useEngagementChange>["mutate"]>[0];

it("puts each answer on the engagement it names, also when another change was sent meanwhile", async () => {
  const cache = createQueryClient();
  const list = ["stewardiq", "desk", "engagements", "open"];
  cache.setQueryData(list, [{ engagement_id: "e1", lead: "Ana" }, { engagement_id: "e2", lead: "Ben" }]);
  const { result } = renderHook(() => useEngagementChange(), { wrapper: ({ children }) => <QueryClientProvider client={cache}>{children}</QueryClientProvider> });
  let slow = (_page: unknown) => {};
  await act(async () => {
    result.current.mutate((() => new Promise((done) => { slow = done; })) as Send);
    result.current.mutate((async () => ({ engagement_id: "e2", lead: "Eva" })) as unknown as Send);
  });
  await act(async () => slow({ engagement_id: "e1", lead: "Dora" }));
  expect(cache.getQueryData(list)).toEqual([{ engagement_id: "e1", lead: "Dora" }, { engagement_id: "e2", lead: "Eva" }]);
});
