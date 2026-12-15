// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Rail } from "../src/components/workbench/Rail";

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const rail = () => render(<Rail hash="#/home" inbox={null} onSearch={() => {}} panelShown onPanel={() => {}} />);

describe("Theme button on the rail (spec research-workbench, AC-75)", () => {
  it("starts dark with no stored choice and switches to light and back, storing each choice", () => {
    rail();
    fireEvent.click(screen.getByRole("button", { name: "Theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("arp.theme")).toBe("light");
    fireEvent.click(screen.getByRole("button", { name: "Theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("arp.theme")).toBe("dark");
  });

  it("switches to dark when the page was set light before first paint", () => {
    document.documentElement.dataset.theme = "light";
    rail();
    fireEvent.click(screen.getByRole("button", { name: "Theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});
