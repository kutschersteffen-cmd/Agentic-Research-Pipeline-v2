// The app-wide boundary (audit F1-14): a crash outside the main screen shows a message instead of a blank page.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ErrorBoundary } from "../src/components/ErrorBoundary";

afterEach(cleanup);

describe("ErrorBoundary root", () => {
  it("replaces a crashed app with a message that does not claim the rest still works", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const Boom = () => { throw new Error("rail broke"); };
    render(<ErrorBoundary root><Boom /></ErrorBoundary>);
    expect(screen.getByText("The app stopped working")).toBeTruthy();
    expect(screen.queryByText(/rest of the app still works/)).toBeNull();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    error.mockRestore();
  });
});
