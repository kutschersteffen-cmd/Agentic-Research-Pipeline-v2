// Spec linear-a-brand, slice 4: G sequences and the ? help (AC-29, AC-30, AC-30b, AC-30c, AC-31, AC-32).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { KeyShortcuts } from "../src/components/KeyShortcuts";
import { G_KEYS, INBOX_KEYS } from "../src/lib/keys";

const press = (key: string, target: Element = document.body) => fireEvent.keyDown(target, { key });

beforeEach(() => {
  vi.useFakeTimers();
  window.location.hash = "#/home";
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("G then a letter", () => {
  it.each(G_KEYS)("%s goes to %s", (key, href) => {
    render(<KeyShortcuts pageKeys={[]} />);
    press("g");
    press(key);
    expect(window.location.hash).toBe(href);
  });

  it("shows the G hint for 1.2 s, and a key after the wait does nothing", () => {
    render(<KeyShortcuts pageKeys={[]} />);
    press("g");
    expect(screen.getByText("G …")).toBeTruthy();
    act(() => { vi.advanceTimersByTime(1400); });
    expect(screen.queryByText("G …")).toBeNull();
    press("i");
    expect(window.location.hash).toBe("#/home");
  });

  it("does nothing for a key that is no destination, and consumes it", () => {
    render(<KeyShortcuts pageKeys={[]} />);
    const page = vi.fn();
    document.addEventListener("keydown", page);
    press("g");
    press("x");
    press("i");
    document.removeEventListener("keydown", page);
    expect(window.location.hash).toBe("#/home");
    expect(page.mock.calls.map(([e]) => (e as KeyboardEvent).key)).toEqual(["g", "i"]); // `x` was consumed
  });

  it("keeps a page shortcut from seeing the key after G", () => {
    render(<KeyShortcuts pageKeys={[]} />);
    const page = vi.fn();
    document.addEventListener("keydown", page);
    press("g");
    press("a");
    document.removeEventListener("keydown", page);
    expect(window.location.hash).toBe("#/argus");
    expect(page.mock.calls.map(([e]) => (e as KeyboardEvent).key)).toEqual(["g"]); // the `a` after it never reaches a page
  });

  it("ignores keys typed into a field", () => {
    render(<><KeyShortcuts pageKeys={[]} /><input aria-label="q" /></>);
    const input = screen.getByLabelText("q");
    press("g", input);
    press("i", input);
    expect(window.location.hash).toBe("#/home");
    expect(screen.queryByText("G …")).toBeNull();
  });
});

describe("?", () => {
  it("opens the Keyboard shortcuts dialog with the global and the page keys, and Escape closes it", () => {
    render(<KeyShortcuts pageKeys={INBOX_KEYS} />);
    press("?");
    const dialog = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
    const kbds = [...dialog.querySelectorAll("kbd")].map((k) => k.textContent);
    for (const k of ["⌘K", "G", "I", "J", "K", "A", "O", "R", "/"]) expect(kbds).toContain(k);
    expect(kbds).not.toContain("E");
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
