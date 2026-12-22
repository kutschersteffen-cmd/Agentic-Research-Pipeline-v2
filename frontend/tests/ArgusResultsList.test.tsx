// The checks list in the review (Argus results/detail, PR 1).
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { CheckList } from "../src/components/CheckList";

const cite = { doc_id: "d", doc_type: "10-K", quote: "the quote", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf" };

describe("CheckList", () => {
  const steps = [
    { id: "extract", category: "EXTRACT", state: "pass", text: "The extractor read 8.7.", citation: { ...cite } },
    { id: "range", category: "RULE", state: "warn", text: "Outside the range." },
    { id: "you", category: "YOU", state: "open", text: "Waiting for your decision." },
  ] as never;

  it("counts the steps and names each state for a screen reader", () => {
    render(<CheckList steps={steps} />);
    expect(screen.getByText("1 ✓")).toBeTruthy();
    expect(screen.getByText("1 ⚠")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Checks applied to this value" }).textContent).toContain("warning: ");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("makes a step with a quote a button that reports the step", () => {
    const onSelect = vi.fn();
    render(<CheckList steps={steps} onSelect={onSelect} selectedId="extract" />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(1);
    expect(within(buttons[0]).getByText("EXTRACT")).toBeTruthy();
    fireEvent.click(buttons[0]);
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "extract" }));
    expect(buttons[0].closest("li")!.getAttribute("aria-current")).toBe("true");
  });

  it("renders nothing without steps", () => {
    const { container } = render(<CheckList steps={[]} />);
    expect(container.innerHTML).toBe("");
  });
});
