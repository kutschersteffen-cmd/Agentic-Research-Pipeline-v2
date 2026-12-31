// Spec nine-medium-ux-findings, slice 3: a failed save says "Could not be saved" where ARP gave no answer, and keeps what was typed.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { typedApi, unwrap } from "../src/api/typedClient";
import { api } from "../src/api/client";
import { DeskForm, Field } from "../src/features/stewardiq/desk/DeskForm";
import { createQueryClient } from "../src/lib/queryClient";
import { saveFailure } from "../src/lib/saveError";
import { useSend } from "../src/lib/useSend";

const SAVED = "Could not be saved. Your text is still here. Try again.";
const text = (body: string, status: number) => new Response(body, { status, headers: { "Content-Type": "text/html" } });
const json = (body: unknown, status: number) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

/** A form whose save is the real typed client against a stubbed network. */
function Form({ pending = false }: { pending?: boolean }) {
  const save = useSend({ mutationFn: async () => unwrap(await typedApi.POST("/api/engagement/desk/engagements", { body: {} as never })) });
  return (
    <DeskForm list="#/engagements" title="New engagement" save="Save" pending={pending || save.isPending} error={save.error} onCancel={() => {}} onSave={() => save.mutate(undefined)}>
      <Field label="Goal"><textarea defaultValue="Publish a plan" /></Field>
    </DeskForm>
  );
}
const open = () => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><Form /></MemoryRouter></QueryClientProvider>);
const save = () => fireEvent.click(screen.getByRole("button", { name: /^Save/ }));

describe("a save that fails", () => {
  it("says Could not be saved when the connection fails at once, and keeps the text (AC-24)", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    open();
    save();
    expect((await screen.findByRole("alert")).textContent).toBe(SAVED);
    expect(document.body.textContent).not.toContain("Failed to fetch");
    expect((screen.getByLabelText("Goal") as HTMLTextAreaElement).value).toBe("Publish a plan");
  });
  it("says it for a 500 whose body is no JSON (AC-25) and for a 413 page (AC-82)", async () => {
    for (const [body, status] of [["Internal Server Error", 500], ["<html>Request Entity Too Large</html>", 413]] as const) {
      vi.stubGlobal("fetch", () => Promise.resolve(text(body, status)));
      open();
      save();
      expect((await screen.findByRole("alert")).textContent).toBe(SAVED);
      cleanup();
    }
  });
  it("shows the text of ARP's own answer as today (AC-26)", async () => {
    vi.stubGlobal("fetch", () => Promise.resolve(json({ detail: "until: choose a day" }, 422)));
    open();
    save();
    expect((await screen.findByRole("alert")).textContent).toBe("until: choose a day");
  });
  it("says No answer yet for a 504 (AC-27)", async () => {
    vi.stubGlobal("fetch", () => Promise.resolve(text("Gateway Timeout", 504)));
    open();
    save();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/^No answer yet\. It may have been saved\./));
  });
  it("says No answer yet for a connection that breaks more than 5 seconds after the press (AC-27)", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.stubGlobal("fetch", () => { vi.setSystemTime(Date.now() + 6_000); return Promise.reject(new TypeError("Failed to fetch")); });
    open();
    save();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/^No answer yet\. It may have been saved\./));
  });
  it("can be pressed again, and the message is gone with the next answer (AC-28)", async () => {
    let fail = true;
    vi.stubGlobal("fetch", () => (fail ? Promise.reject(new TypeError("Failed to fetch")) : Promise.resolve(json({ engagement_id: "e1" }, 200))));
    open();
    save();
    await screen.findByText(SAVED);
    fail = false;
    save();
    await waitFor(() => expect(screen.queryByText(SAVED)).toBeNull());
  });
});

describe("how a failure reads", () => {
  it("leaves errors the client did not tag as they are", () => {
    expect(saveFailure(new Error("502: The model service did not answer."))).toBeNull();
    expect(saveFailure(null)).toBeNull();
  });
  it("tags what the old client throws too", async () => {
    vi.stubGlobal("fetch", () => Promise.resolve(text("Bad Gateway", 502)));
    const error = await api.getCompany("x").catch((e: unknown) => e);
    expect(saveFailure(error)).toBe("none");
  });
});
