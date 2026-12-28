import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { AnswerVotes } from "../src/features/stewardiq/voting/AnswerVotes";
import { votingApi } from "../src/features/stewardiq/voting/api";
import { german, germanText } from "../src/features/stewardiq/voting/german";
import { recordWidgets } from "../src/features/stewardiq/voting/voteRecord";
import { votesOf } from "../src/features/stewardiq/voting/cube";
import { cube, guidelines } from "./votingFixture";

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
