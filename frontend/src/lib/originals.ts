import { queryOptions } from "@tanstack/react-query";
import { API_BASE } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";

// The original page behind any citation (`/api/originals/{kind}/{ref}`): one way to it, whatever address a page has for the document.

type Kind = "file" | "web" | "barrier" | "bond" | "research" | "rfp" | "vote" | "library";
export type OriginalRef = { kind: Kind; ref: string };
export type OriginalPlace = components["schemas"]["OriginalPlace"];

const base64url = (text: string) => btoa(String.fromCharCode(...new TextEncoder().encode(text))).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
const decoded = (parts: string[]) => {
  try {
    return parts.map(decodeURIComponent).join("/");
  } catch {
    return null; // a broken %-escape names no document
  }
};

/** Our own addresses of a document's file, and what each is called at the server. */
const OURS: [RegExp, Kind][] = [
  [/^\/api\/documents\/([^/]+)\/([^/]+)\/([^/]+)\/raw$/, "file"],
  [/^\/api\/transition-barrier\/documents\/(\d+)$/, "barrier"],
  [/^\/api\/argus\/green-bonds\/reports\/([^/]+)$/, "bond"],
  [/^\/api\/transition-projects\/([^/]+)\/research\/documents\/([^/]+)$/, "research"],
  [/^\/api\/rfp\/documents\/(\d+)\/file$/, "rfp"],
  [/^\/api\/data-hub\/library\/documents\/([^/]+)\/file$/, "library"],
  [/^\/api\/stewardship\/voting\/documents\/([^/]+)\/original$/, "vote"],
];

/** The file of a document known by its id in the Data Library. */
export const librarySrc = (docId: string | null | undefined) => (docId ? `/api/data-hub/library/documents/${encodeURIComponent(docId)}/file` : null);

/** The original an address stands for: a file ARP serves, else a web address it may have read. Null for anything else. */
export function originalOf(src: string): OriginalRef | null {
  const address = src.split("#")[0];
  const path = address.startsWith(`${API_BASE}/api/`) ? address.slice(API_BASE.length) : address;
  for (const [pattern, kind] of OURS) {
    const found = pattern.exec(path);
    const name = found && decoded(found.slice(1));
    if (name) return { kind, ref: base64url(name) };
  }
  return /^https?:\/\//i.test(address) && !path.startsWith("/api/") ? { kind: "web", ref: base64url(address) } : null;
}

/** The address its pages stand under (`/pages/2`, `/pages/2/boxes`), as PdfPageView reads them. */
export const originalBase = ({ kind, ref }: OriginalRef) => `${API_BASE}/api/originals/${kind}/${ref}`;

export const placeQuery = (of: OriginalRef, quote: string | undefined, page: number | null | undefined) => queryOptions({
  queryKey: ["original", "place", of.kind, of.ref, quote ?? "", page ?? 0], retry: false, staleTime: Infinity,
  queryFn: async () => unwrap(await typedApi.GET("/api/originals/{kind}/{ref}/place", { params: { path: of, query: { q: quote?.trim() || undefined, page: page ?? undefined } } })),
});
export const htmlQuery = (of: OriginalRef, quote: string | undefined) => queryOptions({
  queryKey: ["original", "html", of.kind, of.ref, quote ?? ""], retry: false, staleTime: Infinity,
  queryFn: async (): Promise<string> => unwrap(await typedApi.GET("/api/originals/{kind}/{ref}/html", { params: { path: of, query: { q: quote?.trim() || undefined } }, parseAs: "text" })),
});
