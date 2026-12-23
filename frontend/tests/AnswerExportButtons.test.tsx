import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API_BASE } from "../src/api/client";
import { TurnCard } from "../src/components/TurnCard";
import { turn } from "./agentTurn";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const DONE = turn({
  turn_id: "turn_abcdef123456",
  route: "read",
  question: "What does the ontology hold?",
  narrative: "It holds companies.",
  result: { companies: [{ name: "SAP" }] },
});
const FILES = ["Word (.docx)", "PowerPoint (.pptx)", "Excel (.xlsx)", "PDF (.pdf)"];

/** The names the page asked the browser to save files under. */
function savedNames(): string[] {
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  URL.createObjectURL = () => "blob:file";
  URL.revokeObjectURL = () => {};
  return names;
}

const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

describe("answer export buttons (spec answer-export, slice 2)", () => {
  it("downloads PowerPoint, Excel and PDF from /api/agent/turns/export/<fmt> named after the turn", async () => {
    const names = savedNames();
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      urls.push(String(input));
      return new Response("file", { status: 200, headers: { "Content-Disposition": 'attachment; filename="arp-answer.bin"' } });
    }));
    render(<TurnCard turn={DONE} />);
    for (const label of ["PowerPoint (.pptx)", "Excel (.xlsx)", "PDF (.pdf)", "Word (.docx)"]) {
      fireEvent.click(button(label));
      await waitFor(() => expect(button(label).disabled).toBe(false));
    }
    expect(urls).toEqual([
      `${API_BASE}/api/agent/turns/export/pptx`, `${API_BASE}/api/agent/turns/export/xlsx`,
      `${API_BASE}/api/agent/turns/export/pdf`, `${API_BASE}/api/agent/turns/export/docx`,
    ]);
    expect(names).toEqual(["arp-answer-turn_abc.pptx", "arp-answer-turn_abc.xlsx", "arp-answer-turn_abc.pdf", "arp-brief-turn_abc.docx"]);
  });

  it("keeps the label of the clicked button, marks it as working and disables all four file buttons meanwhile (AC-35a)", async () => {
    savedNames();
    let finish: (r: Response) => void = () => {};
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { finish = resolve; })));
    render(<TurnCard turn={DONE} />);
    fireEvent.click(button("Excel (.xlsx)"));
    await waitFor(() => expect(button("Excel (.xlsx)").getAttribute("aria-busy")).toBe("true"));
    expect(button("Excel (.xlsx)").disabled).toBe(true);
    for (const label of ["Word (.docx)", "PowerPoint (.pptx)", "PDF (.pdf)"]) expect(button(label).disabled).toBe(true);
    expect(button("Copy brief").disabled).toBe(false);
    finish(new Response("file", { status: 200 }));
    await waitFor(() => expect(button("Excel (.xlsx)").disabled).toBe(false));
  });

  it("disables all four with the Word title when the disclosure scan blocks (AC-36)", () => {
    render(<TurnCard turn={{ ...DONE, narrative: "Following our engagement, the board adopted a sunset clause." }} />);
    const titles = FILES.map((label) => button(label).title);
    expect(FILES.every((label) => button(label).disabled)).toBe(true);
    expect(new Set(titles)).toEqual(new Set(["Rewrite blocked disclosure wording before exporting"]));
  });

  it("shows a refused export where the Word error shows", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Not allowed" }), { status: 403 })));
    render(<TurnCard turn={DONE} />);
    fireEvent.click(button("PDF (.pdf)"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Not allowed"));
    expect(button("PDF (.pdf)").disabled).toBe(false);
  });
});
