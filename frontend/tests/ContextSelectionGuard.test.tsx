// A page whose selection memo has an unstable input must not crash the screen (audit F1-01 to F1-03, F1-04).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { useMemo } from "react";
import { PanelSelectionContext, useContextPanel, useContextSelection } from "../src/lib/contextPanel";

// Like App: the shell owns the panel state and renders the page inline, so each publish re-renders the page.
function Shell({ page }: { page: () => JSX.Element }) {
  const panel = useContextPanel();
  const Page = page;
  return (
    <PanelSelectionContext.Provider value={panel.setSelection}>
      <Page />
      <p data-testid="panel">{panel.selection?.title ?? "empty"}</p>
    </PanelSelectionContext.Provider>
  );
}

afterEach(cleanup);

describe("useContextSelection", () => {
  it("does not crash a page whose memo depends on a new array on every render, and names the page in the console", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken() {
      const rows: string[] = []; // new on every render, like `data ?? []`
      const selection = useMemo(() => ({ title: "Broken page", tabs: {} }), [rows]); // eslint-disable-line react-hooks/exhaustive-deps
      useContextSelection(selection);
      return <h1>Broken page body</h1>;
    }
    render(<Shell page={Broken} />);
    expect(screen.getByText("Broken page body")).toBeTruthy();
    expect(error.mock.calls.some(([m]) => String(m).includes('"Broken page"'))).toBe(true);
    error.mockRestore();
  });

  it("publishes a stable selection and shows it in the panel", () => {
    function Fine() {
      const selection = useMemo(() => ({ title: "Fine page", tabs: {} }), []);
      useContextSelection(selection);
      return null;
    }
    render(<Shell page={Fine} />);
    expect(screen.getByTestId("panel").textContent).toBe("Fine page");
  });
});
