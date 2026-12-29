// @vitest-environment jsdom
// The original page behind a citation, whatever address a page has for the document.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { API_BASE, api } from "../src/api/client";
import { OriginalLink, OriginalPage } from "../src/components/OriginalPage";
import { SourcePanel } from "../src/components/SourcePanel";
import { originalOf } from "../src/lib/originals";
import { createQueryClient } from "../src/lib/queryClient";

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
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("knows every address a citation can have", () => {
  expect([
    `${api.documentRawUrl("ACME", "10-K", "Bericht ü/1.pdf")}#page=4`, api.barrierDocumentUrl(7, 3), api.transitionDocumentUrl("p1", "d 1"),
    `${API_BASE}/api/argus/green-bonds/reports/a%20b.pdf`, "https://www.sec.gov/a.htm#x", "", "mailto:x", `${API_BASE}/api/runs`, `${API_BASE}/api/documents/a/b/%E0%A4%A/raw`,
  ].map(name)).toEqual(["file ACME/10-K/Bericht ü/1.pdf", "barrier 7", "research p1/d 1", "bond a b.pdf", "web https://www.sec.gov/a.htm", null, null, null, null]);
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

it("the source panel finds the page of a report cited without one", async () => {
  place = () => json({ kind: "pdf", page: 6, pages: 10, found: true });
  show(<SourcePanel source={{ title: "r.pdf", src: api.documentRawUrl("ACME", "10-K", "r.pdf"), quote: "net zero by 2045" }} onClose={() => {}} />);
  expect(await screen.findByText("p. 6 / 10")).toBeTruthy();
});
