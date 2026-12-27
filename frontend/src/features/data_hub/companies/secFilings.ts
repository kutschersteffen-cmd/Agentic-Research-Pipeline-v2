import type { S } from "../../../types";
import { dayText } from "../release/format";

/** What the Filings tab says about a company's filings with SEC (spec sec-filings, slice 2). Nothing here reads or draws. */

export type Filing = S["SecStoredFiling"];
export type FilingKind = Filing["kind"];
export type Report = S["SecAnnualReport"];
export type SectionName = S["SecReportSection"]["name"];

export const SECTION_NAMES: Record<SectionName, string> = {
  business: "Business", risk_factors: "Risk factors", legal_proceedings: "Legal proceedings", management_discussion: "Management discussion",
};
export const sectionOf = (v: string | null): SectionName => (v && v in SECTION_NAMES ? (v as SectionName) : "business");

export const KIND_NAMES: Record<FilingKind, string> = {
  annual: "Annual reports", interim: "Interim reports", event: "Events (8-K)", proxy: "Proxy", ownership: "Large shareholders", other: "Other",
};

/** The items of an 8-K in words; one that is not here, such as 9.01 for exhibits, says nothing about the event. */
const ITEMS: Record<string, string> = {
  "1.01": "Material agreement signed", "1.02": "Material agreement ended", "1.03": "Bankruptcy", "1.05": "Cybersecurity incident",
  "2.01": "Acquisition or disposal", "2.02": "Results", "2.03": "New debt", "2.04": "Debt due early", "2.05": "Restructuring", "2.06": "Impairment",
  "3.01": "Listing notice", "3.02": "Shares sold privately", "3.03": "Change of shareholder rights", "4.01": "Change of auditor", "4.02": "Earlier accounts not reliable",
  "5.01": "Change of control", "5.02": "Change of directors or officers", "5.03": "Change of bylaws", "5.05": "Code of ethics", "5.07": "Shareholder votes",
  "5.08": "Date of shareholder meeting", "7.01": "Investor information", "8.01": "Other event",
};
const FORMS: Record<string, string> = {
  "10-K": "Annual report", "10-KT": "Annual report for a changed fiscal year", "20-F": "Annual report", "40-F": "Annual report", ARS: "Annual report to shareholders",
  "10-Q": "Quarterly report", "6-K": "Interim report or announcement", "DEF 14A": "Proxy statement", "PRE 14A": "Preliminary proxy statement",
  "PRER14A": "Preliminary proxy statement", "PREC14A": "Preliminary proxy statement, contested", DEFA14A: "Additional proxy material", DEFM14A: "Proxy statement on a merger",
  DEFC14A: "Proxy statement, contested", PX14A6G: "Letter from a shareholder on a vote", "SC 13D": "Large stake with influence", "SCHEDULE 13D": "Large stake with influence",
  "SC 13G": "Large passive stake", "SCHEDULE 13G": "Large passive stake", "NT 10-K": "Annual report late", "NT 10-Q": "Quarterly report late",
  "S-4": "Shares issued for a merger", SD: "Conflict minerals report", "25": "Listing ended",
};

/** What a filing reports, in words. */
export function reportText({ form, items }: Pick<Filing, "form" | "items">): string {
  const [plain, amended] = [form.replace(/\/A$/, ""), form.endsWith("/A")];
  const words = plain === "8-K" ? items.split(",").map((i) => ITEMS[i.trim()]).filter(Boolean).join(", ") || "Exhibits only" : FORMS[plain] ?? plain;
  return amended ? `${words}, amended` : words;
}

export const votesText = (pct: number): string => `Vote on executive pay: ${pct.toFixed(1)}% for`;
export const sourceText = (f: S["SecFiling"]): string => `${f.form} of ${dayText(f.filed_at)}`;

/** Roughly how long a section is to read. */
export function wordsText(characters: number): string {
  const words = Math.round(characters / 610) * 100;
  return words < 100 ? "under 100 words" : `${words.toLocaleString("en-US")} words`;
}

export type Block = { kind: "heading"; text: string } | { kind: "text"; text: string } | { kind: "table"; rows: string[][] };
const PAGE_NUMBER = /^[\divx|\s–-]{1,8}$/i;

/** The cells of a table's line that say something; `$ | 215,938` and `71.1 | %` stand in two cells each in the filing. */
function cellsOf(line: string): string[] {
  const cells: string[] = [];
  let sign = "";
  for (const cell of line.split("|").map((c) => c.trim()).filter(Boolean)) {
    if (/^[$€£(]+$/.test(cell)) sign += cell;
    else if (/^[%)]+$/.test(cell) && cells.length) cells[cells.length - 1] += cell;
    else { cells.push(sign + cell); sign = ""; }
  }
  return cells;
}

/** The rows, all as long as the longest: a head without a name for its first column starts in the second. */
export function evenRows(rows: string[][]): string[][] {
  const width = Math.max(...rows.map((r) => r.length));
  return rows.map((r) => (r.length === 1 ? r : [...Array<string>(width - r.length).fill(""), ...r]));
}

/** The lines, a sentence that goes on in the next line made whole: some filings break it where the printed page did (General Mills). */
function joined(lines: string[]): string[] {
  const out: string[] = [];
  for (const line of lines) {
    const before = out.at(-1);
    if (before && /^[a-z(]/.test(line) && !/[.;:!?]$/.test(before) && !before.includes("|") && !line.includes("|")) out[out.length - 1] = `${before} ${line}`;
    else out.push(line);
  }
  return out;
}

/** The section's text as headings, paragraphs and tables; page numbers are left out. */
export function blocksOf(text: string): Block[] {
  const blocks: Block[] = [];
  for (const line of joined(text.split("\n").map((l) => l.trim()).filter(Boolean))) {
    if (line.includes("|")) {
      const cells = cellsOf(line);
      if (cells.every((c) => /^[-:\s]*$/.test(c))) continue; // the line under a Markdown table's head
      const last = blocks.at(-1);
      if (last?.kind === "table") last.rows.push(cells);
      else blocks.push({ kind: "table", rows: [cells] });
    } else if (!PAGE_NUMBER.test(line)) {
      const plain = line.replace(/^#+\s*/, "");
      blocks.push({ kind: plain !== line || (plain.length < 110 && !/[.,;:]$/.test(plain)) ? "heading" : "text", text: plain });
    }
  }
  return blocks;
}

/** What reports say before they come to the company: who "we" is, that forecasts may fail, which marks are whose, where to read more. */
const ABOUT_THE_REPORT = /^[•·●▪–-]|^item 1|forward-looking|unless the context|as used herein|internet site|, see (note|“?item)|(refers?|referred) to |references to |incorporated (herein )?by reference|registered trademark|this (annual )?report|form (10-k|20-f)|executive offices|our registered office|available information|free of charge|electronically filed|agent for service|following table|legal (and corporate |and commercial )?name/i;

/** The first paragraph of the Business section that says something about the company; one that starts with a small letter is the rest of a sentence. */
export const firstParagraph = (text: string): string | undefined =>
  blocksOf(text).flatMap((b) => (b.kind === "text" && b.text.length >= 140 && !/^[a-z]/.test(b.text) && !ABOUT_THE_REPORT.test(b.text) ? [b.text] : []))[0];

/** The text cut at every place of the phrase searched for, whatever its capitals and line breaks; every second part is a match. */
export function cutAtMatches(text: string, phrase: string): string[] {
  if (phrase.trim().length < 2) return [text];
  const pattern = phrase.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
  return text.split(new RegExp(`(${pattern})`, "i"));
}
