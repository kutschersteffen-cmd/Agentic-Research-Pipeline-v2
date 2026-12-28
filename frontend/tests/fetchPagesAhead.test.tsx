import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchPagesAhead } from "../src/lib/pagesAhead";

const prefetched = () => [...document.head.querySelectorAll('link[rel="prefetch"]')].map((link) => link.getAttribute("href"));

afterEach(() => {
  document.head.replaceChildren();
  vi.unstubAllGlobals();
});

describe("fetchPagesAhead", () => {
  it("has the browser store the files of the pages, without applying a page's styles", async () => {
    const page = { file: "assets/Runs.js", css: ["assets/Runs.css"], isDynamicEntry: true };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ "src/features/argus/Runs.tsx": page }))));
    await fetchPagesAhead();
    expect(prefetched()).toEqual(["/assets/Runs.js", "/assets/Runs.css"]);
    expect(document.head.querySelector('link[rel="stylesheet"]')).toBeNull();
  });

  it("does nothing where the build has no file list", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 })));
    await fetchPagesAhead();
    expect(prefetched()).toEqual([]);
  });
});
