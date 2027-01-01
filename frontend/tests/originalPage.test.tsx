// @vitest-environment jsdom
// The original page behind a citation, whatever address a page has for the document.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import * as client from "../src/api/client";
import { API_BASE, api } from "../src/api/client";
import { EvidencePane } from "../src/components/EvidencePane";
import { HtmlOriginal } from "../src/components/HtmlOriginal";
import { OriginalLink, OriginalPage } from "../src/components/OriginalPage";
import { SourceTab } from "../src/components/review/ItemPanel";
import { SourcePanel } from "../src/components/SourcePanel";
import { originalOf } from "../src/lib/originals";
import { createQueryClient } from "../src/lib/queryClient";
import type { ItemContext } from "../src/types";

const name = (src: string) => {
  const of = originalOf(src);
  return of && `${of.kind} ${new TextDecoder().decode(Uint8Array.from(atob(of.ref.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0)))}`;
};
let place: () => Response;
let calls: URL[];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const show = (node: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{node}</QueryClientProvider>);

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "http://x");
    calls.push(url);
    if (url.pathname.endsWith("/place")) return place();
    if (url.pathname.endsWith("/html")) return new Response("<html><body><mark id='quote'>q</mark></body></html>", { headers: { "Content-Type": "text/html" } });
    return url.pathname.endsWith("/boxes") ? json({ boxes: [] }) : new Response(new Blob(["x"], { type: "image/png" }));
  }));
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  URL.createObjectURL ??= () => "blob:x";
  URL.revokeObjectURL ??= () => {};
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("knows every address a citation can have", () => {
  expect([
    `${api.documentRawUrl("ACME", "10-K", "Bericht ü/1.pdf")}#page=4`, api.barrierDocumentUrl(7, 3), api.transitionDocumentUrl("p1", "d 1"),
    `${API_BASE}/api/argus/green-bonds/reports/a%20b.pdf`, `${API_BASE}/api/rfp/documents/5/file`, "https://www.sec.gov/a.htm#x", "", "mailto:x", `${API_BASE}/api/runs`, `${API_BASE}/api/documents/a/b/%E0%A4%A/raw`,
  ].map(name)).toEqual(["file ACME/10-K/Bericht ü/1.pdf", "barrier 7", "research p1/d 1", "bond a b.pdf", "rfp 5", "web https://www.sec.gov/a.htm", null, null, null, null]);
});

describe("the page", () => {
  const page = (o = {}) => show(<OriginalPage title="Report" src="https://example.org/r.pdf" quote="net zero by 2045" page={9} {...o} />);

  it("is the one the server found the quote on, not the one that was cited", async () => {
    place = () => json({ kind: "pdf", page: 12, pages: 80, found: true });
    page();
    expect(await screen.findByText("p. 12 / 80")).toBeTruthy();
    expect(Object.fromEntries(calls[0].searchParams)).toEqual({ q: "net zero by 2045", page: "9" });
    await waitFor(() => expect(calls.some((c) => c.pathname.endsWith("/pages/12"))).toBe(true));
    expect(screen.queryByText(/not found word for word/)).toBeNull();
  });
  it("says when it is only the cited page", async () => {
    place = () => json({ kind: "pdf", page: 9, pages: 80, found: false });
    page();
    expect(await screen.findByText("The quote was not found word for word. This is the cited page.")).toBeTruthy();
    expect(calls.some((c) => c.pathname.endsWith("/boxes"))).toBe(false);
  });
  it("is the filing itself for an HTML original", async () => {
    place = () => json({ kind: "html", page: null, pages: 3, found: true });
    page();
    expect((await screen.findByTitle("Original filing")).getAttribute("sandbox")).toBe("allow-same-origin");
  });
  it("offers the passage and the publisher for a document ARP does not hold", async () => {
    place = () => json({ detail: "ARP does not hold this document" }, 404);
    page({ src: `${API_BASE}/api/argus/green-bonds/reports/r.pdf`, web: "https://bank.example/r.pdf" });
    expect(await screen.findByText(/ARP does not hold this document/)).toBeTruthy();
    expect(screen.getByText("net zero by 2045")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it at the publisher" }).getAttribute("href")).toBe("https://bank.example/r.pdf");
  });
  it("can be asked for again when the server failed", async () => {
    place = () => json({}, 500);
    page();
    await screen.findByRole("alert");
    expect(screen.getByRole("link", { name: "Open it at the publisher" })).toBeTruthy();
    place = () => json({ kind: "other", page: null, pages: null, found: false });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/This file has no pages to show/)).toBeTruthy();
  });
});

it("a source link opens the page here, and a tab with Ctrl", async () => {
  place = () => json({ kind: "pdf", page: 2, pages: 4, found: true });
  show(<OriginalLink title="Report" src="https://example.org/r.pdf">Page 2</OriginalLink>);
  const link = screen.getByRole("link", { name: "Page 2" });
  link.addEventListener("click", (e) => e.ctrlKey && e.preventDefault()); // jsdom cannot open a tab
  fireEvent.click(link, { ctrlKey: true });
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(link);
  expect(await screen.findByRole("dialog", { name: "Report" })).toBeTruthy();
});

it("Ctrl or the middle button opens a file of ARP in a tab with the sign-in, and the window when that fails", async () => {
  place = () => json({ kind: "pdf", page: 2, pages: 4, found: true });
  const openFile = vi.spyOn(client, "openFile").mockResolvedValue();
  show(<OriginalLink title="Report" src={api.barrierDocumentUrl(7, 3)}>Page 3</OriginalLink>);
  const link = screen.getByRole("link", { name: "Page 3" });
  fireEvent.click(link, { ctrlKey: true });
  fireEvent(link, new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1 }));
  expect(openFile.mock.calls).toEqual([[api.barrierDocumentUrl(7, 3), "Report"], [api.barrierDocumentUrl(7, 3), "Report"]]);
  expect(screen.queryByRole("dialog")).toBeNull();
  openFile.mockRejectedValue(new Error("gone"));
  fireEvent.click(link, { ctrlKey: true });
  expect(await screen.findByRole("dialog", { name: "Report" })).toBeTruthy();
});

it("the source panel finds the page of a report cited without one", async () => {
  place = () => json({ kind: "pdf", page: 6, pages: 10, found: true });
  show(<SourcePanel source={{ title: "r.pdf", src: api.documentRawUrl("ACME", "10-K", "r.pdf"), quote: "net zero by 2045" }} onClose={() => {}} />);
  expect(await screen.findByText("p. 6 / 10")).toBeTruthy();
});

describe("a filing laid out as pages", () => {
  const load = (body: string, onEnlarge?: () => void) => {
    show(<HtmlOriginal html="" onEnlarge={onEnlarge} />);
    const doc = document.implementation.createHTMLDocument();
    doc.body.innerHTML = body;
    // jsdom lays nothing out: each page starts 1,000 px below the one before, and the frame stands at `top`
    let top = 0;
    const scrollTo = vi.fn((_: number, y: number) => { top = y; doc.dispatchEvent(new Event("scroll")); });
    doc.querySelectorAll("[data-y]").forEach((e) => { e.getBoundingClientRect = () => ({ top: Number(e.getAttribute("data-y")) - top }) as DOMRect; });
    Object.defineProperty(doc, "defaultView", { value: { innerHeight: 300, get scrollY() { return top; }, scrollTo } });
    const frame = screen.getByTitle("Original filing");
    Object.defineProperty(frame, "contentDocument", { value: doc });
    fireEvent.load(frame);
    return doc;
  };
  const PAGES = '<a id="page-1" data-y="0"></a><a id="page-2" data-y="1000"></a><mark id="quote" data-y="1500">q</mark><a id="page-3" data-y="2000"></a>';

  it("stays readable in a narrow pane and scrolls sideways to the quote", () => {
    for (const [fitMark, zoom, left] of [[true, 560 / 864, 392], [false, 300 / 864, 0]] as const) {
      show(<HtmlOriginal html="" fitMark={fitMark} />);
      const doc = document.implementation.createHTMLDocument();
      doc.body.innerHTML = '<mark id="quote">q</mark>';
      Object.defineProperties(doc.documentElement, { clientWidth: { value: 300 }, scrollWidth: { value: 300 } });
      doc.getElementById("quote")!.getBoundingClientRect = () => ({ top: 90, left: fitMark ? 400 : 200, right: fitMark ? 500 : 250 }) as DOMRect;
      const scrollTo = vi.fn();
      Object.defineProperty(doc, "defaultView", { value: { innerHeight: 300, innerWidth: 300, scrollX: 0, scrollY: 0, scrollTo } });
      const frame = screen.getByTitle("Original filing");
      Object.defineProperty(frame, "contentDocument", { value: doc });
      fireEvent.load(frame);
      expect(Number(doc.documentElement.style.getPropertyValue("zoom"))).toBeCloseTo(zoom);
      expect(scrollTo).toHaveBeenCalledWith(left, 0);
      cleanup();
    }
  });

  it("opens at the quote, turns its pages and comes back to the passage", () => {
    load(PAGES);
    expect(screen.getByText("Page 2 of 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByText("Page 3 of 3")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Next page" }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "To the passage" }));
    expect(screen.getByText("Page 2 of 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(screen.getByText("Page 1 of 3")).toBeTruthy();
    expect(screen.queryByText(/Pictures are not stored/)).toBeNull();
  });
  it("puts a box in place of a picture that is not stored, says so, and can be enlarged", () => {
    const enlarge = vi.fn();
    const picture = load(`${PAGES}<img alt="tick" style="width:400px">`, enlarge).querySelector("img")!;
    expect([picture.title, picture.getAttribute("style")]).toEqual(["tick", null]);
    expect(screen.getByText(/Pictures are not stored/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Enlarge" }));
    expect(enlarge).toHaveBeenCalledOnce();
  });
});

it("the source panel shows a filing's own page first, and its stored text on demand", async () => {
  place = () => json({ kind: "html", page: null, pages: 3, found: true });
  const text = { run_id: "r", item_key: "k", doc_id: "d", doc_type: "10-K", page: null, pages: null, page_start: 0, page_text: "net zero by 2045", char_start: 0, char_end: 8 };
  show(<SourcePanel source={{ title: "10-K", src: api.documentRawUrl("ACME", "10-K", "ar.htm"), quote: "net zero", text: text as never }} onClose={() => {}} />);
  expect(await screen.findByTitle("Original filing")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show text" }));
  expect(screen.queryByTitle("Original filing")).toBeNull();
});

it("a value to review shows its filing beside the passage", async () => {
  place = () => json({ kind: "html", page: null, pages: 3, found: true });
  vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
  const evidence = { doc_id: "d", doc_type: "10-K", company_id: "ACME", source_filename: "ar.htm", quote: "net zero by 2045", page: null };
  show(<SourceTab runId="r" itemKey="k" ctx={{ evidence: [evidence], value: { value: 2045 } } as unknown as ItemContext} />);
  fireEvent.click(await screen.findByRole("button", { name: "Original" }));
  expect(await screen.findByTitle("Original filing")).toBeTruthy();
});

describe("the evidence of a decision", () => {
  const sources = [
    { quote: "Net sales 32,494", title: "Report", src: "/api/documents/ACME/10-K/r.pdf/raw", page: 55, place: "Page 55" },
    { quote: "We make pumps", title: "Note", src: null, place: "Note" },
  ];

  it("is the original page; the text ARP read is a press away and says what it is", async () => {
    place = () => json({ kind: "pdf", page: 55, pages: 80, found: true });
    show(<EvidencePane sources={sources} value="32,494" />);
    expect(await screen.findByText("p. 55 / 80")).toBeTruthy();
    expect(screen.queryByText("“Net sales 32,494”")).toBeNull();
    await waitFor(() => expect(calls.filter((c) => c.pathname.endsWith("/boxes")).map((c) => c.searchParams.get("q"))).toContain("32,494")); // the number is marked too
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("“Net sales 32,494”")).toBeTruthy();
    expect(screen.getByText("This is the text ARP read, not the original page.")).toBeTruthy();
  });

  it("says so when ARP has no original", () => {
    place = () => json({ kind: "other", found: false });
    show(<EvidencePane sources={sources} />);
    fireEvent.click(screen.getByRole("button", { name: "Next source" }));
    expect(screen.getByText("“We make pumps”")).toBeTruthy();
    expect(screen.getByText(/^ARP has no original of this source/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Original" })).toBeNull();
  });
});
