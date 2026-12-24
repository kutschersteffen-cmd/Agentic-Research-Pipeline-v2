import { act, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { api } from "../src/api/client";
import { AgentBoard } from "../src/components/AgentBoard";

test("an open diagram takes the colours of the new theme after a switch", async () => {
  const root = document.documentElement;
  root.dataset.theme = "dark";
  const pixel = () => (root.dataset.theme === "light" ? [250, 250, 250, 255] : [10, 10, 10, 255]);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    { fillRect: () => {}, getImageData: () => ({ data: pixel() }) } as unknown as CanvasRenderingContext2D);
  const block = { block_id: "b1", kind: "diagram", title: "Flow", source: "flowchart LR\n  a:::Ops --> b", origin: "user", unverified: [] };
  vi.spyOn(api, "getBoard").mockResolvedValue({ blocks: [block] } as unknown as Awaited<ReturnType<typeof api.getBoard>>);
  render(<AgentBoard planId="p1" planStatus="done" idPrefix="t" />);
  const swatch = (await screen.findByText("Ops")).querySelector("i")!;
  expect(swatch.style.background).toBe("rgb(10, 10, 10)");
  await act(async () => { root.dataset.theme = "light"; });
  expect(swatch.style.background).toBe("rgb(250, 250, 250)");
});
