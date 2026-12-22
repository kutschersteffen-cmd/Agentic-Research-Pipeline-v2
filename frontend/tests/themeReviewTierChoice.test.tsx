import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ItemControls, type QueueItem } from "../src/components/RunReviewList";

// A theme run's override is one of the four tiers the review route takes, not free text (review finding S3-08).

vi.mock("../src/api/client", () => ({ api: { submitThemeReview: vi.fn().mockResolvedValue({}), getTransitionPlanReviewHistory: vi.fn() } }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "a1", name: "Alice", role: "analyst" }) }));

const q = {
  kind: "theme", runId: "theme_1", item: { item_key: "c1:a1" },
  review: { run_id: "theme_1", run_type: "theme", kind: "other", item_key: "c1:a1", state: "pending", escalated: false, high_risk: false, decision: null, payload: {} },
} as unknown as QueueItem;

afterEach(cleanup);

describe("overriding a theme match", () => {
  it("offers the four tiers and sends the one picked", async () => {
    const onDone = vi.fn();
    render(<ItemControls q={q} reviewer="Alice" onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /Override/ }));
    const pick = screen.getByLabelText("Corrected value") as HTMLSelectElement;
    expect(pick.tagName).toBe("SELECT");
    expect([...pick.options].map((o) => o.value)).toEqual(["", "High", "Medium", "Low", "None"]);
    expect((screen.getByRole("button", { name: "Submit override" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(pick, { target: { value: "Low" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit override" }));
    await waitFor(() => expect(api.submitThemeReview).toHaveBeenCalledWith("theme_1", expect.objectContaining({ item_key: "c1:a1", decision: "edit", edited_value: { value: "Low" } })));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });
});
