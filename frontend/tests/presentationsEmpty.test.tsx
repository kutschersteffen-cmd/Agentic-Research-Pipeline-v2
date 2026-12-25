// Spec new-screens slice 8: the empty page of Presentations in Agent ARP says what to do, and its button opens the plan by hand.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ReportBuilder } from "../src/pages/ReportBuilder";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("with no presentation: the title, the way it works, and a button that opens the plan by hand", async () => {
  vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [] } as never);
  vi.spyOn(api, "listReports").mockResolvedValue({ reports: [] } as never);
  const { container } = render(<ReportBuilder onOpen={() => undefined} onSelection={() => undefined} />);
  expect(await screen.findByText("No presentations yet")).toBeTruthy();
  expect(screen.getByText("Describe it below. ARP writes the storyline first, you approve it, then the slides are made.")).toBeTruthy();
  const details = container.querySelector<HTMLDetailsElement>("details.plan-by-hand")!;
  expect(details.open).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Build the plan by hand" }));
  await waitFor(() => expect(details.open).toBe(true));
});

it("with presentations: no empty page", async () => {
  vi.spyOn(api, "listReportTemplates").mockResolvedValue({ templates: [] } as never);
  vi.spyOn(api, "listReports").mockResolvedValue({ reports: [{ report_id: "r1", title: "Q3 pack", status: "completed", created_at: "2026-12-01T00:00:00Z", output_formats: ["pptx"] }] } as never);
  render(<ReportBuilder onOpen={() => undefined} onSelection={() => undefined} />);
  expect(await screen.findByText("Start a new one in the box below, or open one of these.")).toBeTruthy();
  expect(screen.queryByText("No presentations yet")).toBeNull();
});
