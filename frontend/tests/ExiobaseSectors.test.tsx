import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ActivityEditorTable } from "../src/components/ActivityEditorTable";
import { PortfolioView } from "../src/pages/value-chain/PortfolioView";
import type { ActivityDefinition } from "../src/types";

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("EXIOBASE sectors UI and client", () => {
  it("fetches EXIOBASE sectors from /api/value-chain/codes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify([{ name: "Copper production" }, { name: "Aluminium production" }]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    const sectors = await api.valueChainCodes();
    expect(sectors).toEqual([{ name: "Copper production" }, { name: "Aluminium production" }]);
  });
});
