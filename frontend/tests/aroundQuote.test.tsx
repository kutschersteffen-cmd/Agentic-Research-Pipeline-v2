import { describe, expect, it } from "vitest";
import { aroundQuote } from "../src/lib/reviewRows";
import type { EvidenceSpan } from "../src/types";

/** A cited span on a page that starts at `pageStart` of the document. */
const span = (pageText: string, cited: string, quote: string, pageStart = 100): EvidenceSpan => {
  const at = pageText.lastIndexOf(cited);
  return { doc_id: "d", doc_type: "10-K", title: null, company_id: null, source_filename: null, page: 2, quote,
    char_start: pageStart + at, char_end: pageStart + at + cited.length, page_start: pageStart, page_text: pageText };
};

describe("aroundQuote", () => {
  it("places a quote with a printed sign in an older reading that stores it as an entity", () => {
    expect(aroundQuote(span("M&amp;A first. R&amp;D costs rose. S&amp;P last.", "R&amp;D costs rose.", "R&D costs rose.")))
      .toEqual(["M&A first. ", " S&P last."]);
  });
  it("takes the cited place when the quote occurs twice", () => {
    expect(aroundQuote(span("Sales rose. Then sales fell. Sales rose. End.", "Sales rose.", "Sales rose.")))
      .toEqual(["Sales rose. Then sales fell. ", " End."]);
  });
  it("falls back to the first match, and to nothing", () => {
    const wrong = { ...span("One two three.", "two", "two"), char_start: 900, char_end: 903 };
    expect(aroundQuote(wrong)).toEqual(["One ", " three."]);
    expect(aroundQuote({ ...wrong, quote: "four" })).toEqual(["", ""]);
  });
});
