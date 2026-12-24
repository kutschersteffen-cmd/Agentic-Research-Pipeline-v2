import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { StewardIQList } from "../src/components/workbench/StewardIQList";
import { reviewsApi } from "../src/features/stewardiq/proxybeacon/reviews";
import { kindName, titleOf, type ReviewItem } from "../src/features/stewardiq/review/review";
import { addedTo } from "../src/lib/addedTo";
import { createQueryClient } from "../src/lib/queryClient";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("names the level of an influence claim, which the second person confirms", () => {
  const item = { kind: "triage_item", title: "VOICE L4 validation: Asked for a dated plan", category_label: "Influence claim" } as ReviewItem;
  expect([kindName(item), titleOf(item)]).toEqual(["Influence claim, level 4", "Asked for a dated plan"]);
  expect(kindName({ ...item, title: "Broken commitment: A plan", category_label: "Broken commitment" })).toBe("Broken commitment");
});

it("says when instructions repeat the description instead of hiding it", () => {
  expect(addedTo("Total capex.", "Total capex. Use the group figure.")).toBe("As described above. Use the group figure.");
  expect(addedTo("Total capex.", "Total capex.")).toBe("As described above.");
  expect(addedTo("Total capex.", "Use the group figure.")).toBe("Use the group figure.");
  expect(addedTo("Total capex.", null)).toBe("");
});

it("counts the corrections in the left pane, only inside Proxy Desk", async () => {
  const read = vi.spyOn(reviewsApi, "corrections").mockResolvedValue([{}] as Awaited<ReturnType<typeof reviewsApi.corrections>>);
  const pane = (hash: string) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><StewardIQList hash={hash} onPick={() => {}} /></MemoryRouter></QueryClientProvider>);
  pane("#/stewardiq");
  expect(screen.getByRole("link", { name: "Audit Trail & Export" })).toBeTruthy();
  expect(read).not.toHaveBeenCalled();
  cleanup();
  pane("#/proxybeacon");
  expect(await screen.findByRole("link", { name: "Audit Trail & Export (1)" })).toBeTruthy();
});
