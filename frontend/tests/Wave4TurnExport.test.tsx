import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API_BASE } from "../src/api/client";
import { TurnCard } from "../src/components/TurnCard";
import {
  buildTurnHtmlDocument,
  buildTurnMarkdown,
  copyTurnToClipboard,
  downloadTurnFile,
  tableColumns,
} from "../src/lib/turnExport";
import { turn } from "./agentTurn";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const SAMPLE_TURN = turn({
  turn_id: "turn_share_1234",
  route: "code",
  skill: "voice-portfolio-stewardship",
  capability: null,
  exploration_id: "exp_1",
  question: "What is our stance on Big Tech governance?\n[Output format: Executive Brief]",
  narrative: "## Bottom Line\nAM cast **18 AGAINST** votes (`MTG-2026`).\n- Alphabet: Dual-class",
  narrative_unverified: [],
  result: {
    audience: "external",
    summary: { total_items: 42, against_management_count: 18 },
    excluded_dialogues_count: 14,
    masked_l3_count: 2,
    rows: [{ issuer: "Alphabet Inc.", vote: "FOR" }],
  },
});

describe("Wave 4 — Shareable Executive Brief exports (Copy, Word .docx, Deck)", () => {
  it("builds clean executive Markdown and HTML documents with KPIs, narrative, tables, and VOICE footnotes", () => {
    const md = buildTurnMarkdown(SAMPLE_TURN);
    expect(md).toContain("# What is our stance on Big Tech governance?");
    expect(md).not.toContain("[Output format:");
    expect(md).toContain("Format: Executive Brief");
    expect(md).toContain("**Total Items:** 42");
    expect(md).toContain("| Issuer | Vote |");
    expect(md).toContain("14 informational dialogues excluded");

    const html = buildTurnHtmlDocument(SAMPLE_TURN);
    expect(html).toContain("<!DOCTYPE html>");
    expect(html).toContain("Numbers Verified");
    expect(html).toContain("External-Safe");
    expect(html).toContain("<strong>18 AGAINST</strong>");
    expect(html).toContain("Alphabet Inc.");
  });

  it("copies rich HTML + Markdown to clipboard and falls back cleanly to plain text", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const mode = await copyTurnToClipboard(SAMPLE_TURN);
    expect(mode).toBe("text");
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText.mock.calls[0][0]).toContain("# What is our stance on Big Tech governance?");
  });

  it("downloads .docx via POST /api/agent/turns/export/docx", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(String(input)).toBe(`${API_BASE}/api/agent/turns/export/docx`);
      expect(init?.method).toBe("POST");
      return new Response("PK\x03\x04", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const createUrl = URL.createObjectURL;
    const revokeUrl = URL.revokeObjectURL;
    URL.createObjectURL = () => "blob:docx";
    URL.revokeObjectURL = () => {};
    try {
      await downloadTurnFile(SAMPLE_TURN, "docx");
      expect(fetchMock).toHaveBeenCalledTimes(1);
    } finally {
      URL.createObjectURL = createUrl;
      URL.revokeObjectURL = revokeUrl;
    }
  });

  it("renders Copy brief, Word (.docx), and Deck links inside TurnCard ShareBar", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<TurnCard turn={SAMPLE_TURN} />);

    fireEvent.click(screen.getByRole("button", { name: "Copy brief" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Copied!" })).toBeTruthy());
    expect(screen.getByRole("button", { name: "Word (.docx)" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Deck ↗" }).getAttribute("href")).toBe("#/agent?mode=presentation");
  });
});

describe("a turn with earlier reads", () => {
  const TWO = turn({
    route: "read", capability: "query_stewardship", result: { rows: [{ company_name: "RWE AG" }] }, narrative: "Both read.",
    earlier_reads: [{ capability: "query_facts", result: { rows: [{ field_id: "scope1", value: 1 }] } }],
  });

  it("copies both tables, each under its capability", () => {
    const md = buildTurnMarkdown(TWO);
    expect(md.indexOf("## Query Facts")).toBeGreaterThan(-1);
    expect(md.indexOf("## Query Facts")).toBeLessThan(md.indexOf("## Query Stewardship"));
    expect(md).toContain("RWE AG");
    expect(buildTurnHtmlDocument(TWO)).toContain("Query Facts");
  });

  it("sends the earlier reads with the export", async () => {
    let body = "";
    vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      body = String(init?.body);
      return new Response("PK\x03\x04", { status: 200 });
    }));
    URL.createObjectURL = () => "blob:x";
    URL.revokeObjectURL = () => {};
    await downloadTurnFile(TWO, "xlsx");
    expect(JSON.parse(body).earlier_reads).toEqual(TWO.earlier_reads);
  });
});

describe("export table columns", () => {
  it("puts a vote row's named columns first and keeps other tables in key order", () => {
    const vote = { vote: "FOR", item_id: "i", meeting_id: "m", issuer_name: "A", description: "d", meeting_date: "2025-01-01",
      against_management: false, management_recommendation: "FOR" };
    expect(tableColumns([vote], 7)).toEqual(
      ["meeting_date", "issuer_name", "description", "vote", "management_recommendation", "against_management", "item_id"]);
    expect(tableColumns([{ b: 1, a: 2, c: 3 }], 2)).toEqual(["b", "a"]);
  });
});
