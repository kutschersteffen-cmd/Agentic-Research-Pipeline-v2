import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { AnswerVotesFile, type FileRecord } from "../src/features/stewardiq/voting/AnswerVotesFile";
import { AnswerVotes } from "../src/features/stewardiq/voting/AnswerVotes";
import { votingApi } from "../src/features/stewardiq/voting/api";
import { german, germanText } from "../src/features/stewardiq/voting/german";
import { recordWidgets } from "../src/features/stewardiq/voting/voteRecord";
import { votesOf } from "../src/features/stewardiq/voting/cube";
import { cube, guidelines } from "./votingFixture";
import type { FilePart } from "../src/features/stewardiq/voting/FileStage";

// the browser draws the charts; here every part comes back at once, with a table that holds an English word
vi.mock("../src/features/stewardiq/voting/FileStage", () => ({
  FileStage: ({ parts, words, onDrawn }: { parts: FilePart[]; words?: (e: Element) => void; onDrawn: (sheets: unknown[]) => void }) => (
    <div ref={(at) => { if (at) words?.(at); }}>
      <button onClick={() => onDrawn(parts.map((p) => ({ title: p.title, subtitle: "All years.", columns: ["Item", german("Our guideline expects")], rows: [["Pay (derived)", "x"]], png: "" })))}>drawn</button>
      <p>14%</p>{parts.map((p) => <section key={p.key}>{p.table}</section>)}
    </div>
  ),
}));

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the voting record below an answer about votes", () => {
  it("starts with the timeline and shows what the company page of the Proxy Desk shows", () => {
    expect(recordWidgets().map((w) => w.kind)).toEqual(["timeline", "against_by_year", "by_category", "by_year", "peers"]);
  });

  it("finds a company also when only its legal form is written differently", async () => {
    vi.spyOn(votingApi, "cube").mockResolvedValue(cube());
    vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines);
    const name = votesOf(cube()).companies[0].name;
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><AnswerVotes companies={[`${name} Corporation`, "Nobody Ltd"]} /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(screen.getAllByText(name, { exact: false }).length).toBeGreaterThan(0));
    expect(screen.queryByText("Nobody Ltd")).toBeNull();
  });
});

describe("the voting record in the files", () => {
  const file = (language: "de" | "en") => {
    vi.spyOn(votingApi, "cube").mockResolvedValue(cube());
    vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines);
    const onDrawn = vi.fn<(records: FileRecord[]) => void>(), onFailed = vi.fn();
    const name = votesOf(cube()).companies[0].name;
    render(<QueryClientProvider client={createQueryClient()}><AnswerVotesFile companies={[name]} language={language} format="docx" onDrawn={onDrawn} onFailed={onFailed} /></QueryClientProvider>);
    return { onDrawn, onFailed, name };
  };

  it("holds every chart of the company with its table, in German without the English guideline text", async () => {
    const { onDrawn, name } = file("de");
    fireEvent.click(await screen.findByText("drawn"));
    const [record] = onDrawn.mock.calls[0][0];
    expect(record.company).toBe(name);
    expect(record.lead).toMatch(/gegen das Management gestimmt.* Sie gehören nicht zum Audit Trail der Antwort\.$/);
    expect(record.sheets).toHaveLength(recordWidgets().length);
    expect(record.sheets[0].columns).toEqual(["Item"]);
    expect(record.sheets[0].rows).toEqual([["Pay (abgeleitet)"]]);
    expect(screen.getByText("14 %")).toBeTruthy();
  });

  it("stays as the app says it in English", async () => {
    const { onDrawn } = file("en");
    fireEvent.click(await screen.findByText("drawn"));
    const [record] = onDrawn.mock.calls[0][0];
    expect(record.lead).toMatch(/voted against management.* It is not part of the audit trail of the answer\.$/);
    expect(record.sheets[0].rows).toEqual([["Pay (derived)", "x"]]);
    expect(screen.getByText("14%")).toBeTruthy();
  });

  it("says so when the votes do not load", async () => {
    vi.spyOn(votingApi, "cube").mockRejectedValue(new Error("503"));
    vi.spyOn(votingApi, "guidelines").mockResolvedValue(guidelines);
    const onFailed = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><AnswerVotesFile companies={["A"]} language="en" format="docx" onDrawn={() => {}} onFailed={onFailed} /></QueryClientProvider>);
    await waitFor(() => expect(onFailed).toHaveBeenCalledWith("The votes for the file could not be loaded. Try again."), { timeout: 8000 });
  }, 10000);
});

describe("German words in the files", () => {
  it.each([
    ["1a Election: Larry Page", "1a Wahl: Larry Page"], ["74%", "74 %"], ["28.9%", "28,9 %"], ["5 Jun 2026", "5. Juni 2026"], ["Netflix", "Netflix"],
    ["We voted against management on 45 of 69 items (65.2%). Our average across all companies is 28.9%, and 50.8% for Communication Services in North America.",
      "Wir haben bei 45 von 69 Punkten gegen das Management gestimmt (65,2 %). Der Durchschnitt über alle Unternehmen ist 28,9 %, im Sektor Communication Services in Nordamerika 50,8 %."],
  ])("writes %s", (said, expected) => expect(german(said)).toBe(expected));

  it("leaves nothing English in a subtitle of two sentences", () => {
    expect(germanText("Every item we voted against, with its reason. A reason marked (derived) follows from the type of item, all others are published."))
      .toBe("Jeder Punkt, gegen den wir gestimmt haben, mit Begründung. Eine Richtlinie mit (abgeleitet) folgt aus der Art des Punktes, alle anderen nennt die veröffentlichte Begründung.");
  });
});
