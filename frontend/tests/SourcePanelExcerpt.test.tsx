// The excerpt of a source panel (Argus results, review screens and the company page still show one).
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { SourcePanel, type ActiveSource } from "../src/components/SourcePanel";

afterEach(cleanup);

it("reads HTML entities as characters, in the quote and in the stored page", () => {
  const quoteOnly: ActiveSource = { title: "ar.pdf — p. 3", src: "", quote: "Qualification &amp;amp; Referral" };
  const { unmount } = render(<SourcePanel source={quoteOnly} onClose={() => undefined} />);
  expect(document.querySelector(".source-excerpt-page")?.textContent).toBe("Qualification & Referral");
  unmount();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  Element.prototype.scrollIntoView = () => {}; // jsdom has none; the stored-text view scrolls the cited span into view
  const page_text = "R&amp;D sits elsewhere. Skills in the Qualification &amp; Referral department are listed here. Next &lt;section&gt; follows.";
  const start = page_text.indexOf("Referral");
  const text = { run_id: "r", item_key: "k", doc_id: "d", doc_type: "annual_report", page: 1, page_start: 0, page_text, char_start: start, char_end: start + 8 };
  render(<SourcePanel source={{ title: "ar.pdf — p. 1", src: "", text }} onClose={() => undefined} />);
  const page = document.querySelector(".source-excerpt-page");
  expect(page?.textContent).toContain("Qualification & Referral department");
  expect(page?.textContent).not.toContain("&amp;");
  expect(page?.textContent).toContain("R&D sits elsewhere.");
  expect(page?.textContent).toContain("Next <section> follows.");
  expect(page?.querySelector("mark")?.textContent).toBe("Referral");
  vi.unstubAllGlobals();
});
