import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { EmptyCard } from "../src/components/EmptyCard";

afterEach(cleanup);

describe("EmptyCard", () => {
  it("is one marked card with what is missing, what it is for and the next step", () => {
    const { container } = render(<EmptyCard title="No benchmarks yet" text="Name one."><button type="button">New benchmark</button></EmptyCard>);
    expect(container.querySelectorAll('[data-box="card"]')).toHaveLength(1);
    expect(container.textContent).toBe("No benchmarks yetName one.New benchmark");
    expect(screen.getByRole("button", { name: "New benchmark" })).toBeTruthy();
  });

  it("shows the title alone where nothing can be done", () => {
    const { container } = render(<EmptyCard title="Nothing here" />);
    expect(container.querySelector("p")).toBeNull();
  });
});
