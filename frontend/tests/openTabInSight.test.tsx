/** @vitest-environment jsdom */
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DeskTabs } from "../src/features/stewardiq/proxybeacon/DeskTabs";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("brings the open tab of a bar wider than the page to its middle, also after a change of tab", () => {
  // jsdom lays nothing out: each tab is 100 px wide, the bar shows 300
  vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (this: HTMLElement) { return this.tagName === "A" ? [...this.parentElement!.children].indexOf(this) * 100 : 0; });
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(100);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(300);
  const { container, rerender } = render(<DeskTabs tab="analytics" />);
  const bar = container.querySelector("nav")!;
  expect(bar.scrollLeft).toBe(300); // the fifth tab: 400 from the left, 100 before it stay visible
  rerender(<DeskTabs tab="whatif" />);
  expect(bar.scrollLeft).toBe(400);
});
