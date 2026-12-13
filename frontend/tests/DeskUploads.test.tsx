// Desk uploads slice 2 (spec desk-uploads-ledger): the drop zone, the chat's upload list and saving to a company.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { DeskStart } from "../src/pages/desk/DeskStart";
import { DeskChat } from "../src/pages/desk/DeskChat";
import { DeskCard } from "../src/components/argus/DeskCard";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const upload = (over: Record<string, unknown> = {}) => ({
  id: 1, filename: "a.pdf", size_bytes: 10, status: "ready", error: null, detected_company_id: null, detected_company_name: null,
  detection: "none", saved_company_id: null, saved_company_name: null, saved_at: null, created_at: "2026-01-01T00:00:00Z", ...over,
});
const chat = { id: 7, title: "New chat", created_at: "2026-01-01T00:00:00Z", scope: [], turns: [] };

/** Answers fetch by "METHOD path?query" (a key ending in * matches by prefix); records every call. */
function route(routes: Record<string, (init: RequestInit) => Response | unknown>) {
  const calls: { key: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const u = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const key = `${init.method ?? "GET"} ${u.pathname}${u.search}`;
    calls.push({ key, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 500);
    const out = hit[1](init);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

const pdf = (name = "a.pdf") => new File(["%PDF-1.4"], name, { type: "application/pdf" });
const dropOn = (el: HTMLElement, files: File[]) => fireEvent.drop(el, { dataTransfer: { files } });

beforeEach(() => {
  window.location.hash = "";
  sessionStorage.clear();
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("starting a chat by dropping files", () => {
  it("creates the chat, files the picked company first, uploads in drop order and opens the chat", async () => {
    const calls = route({
      "GET /api/desk/companies*": () => ({ total: 1, items: [{ company_id: "acme", name: "Acme Power", reports: 1, reviewed_values: 0, risk_factors: 0, xbrl_first_year: null, xbrl_last_year: null }] }),
      "GET /api/desk/chats*": () => [],
      "POST /api/desk/chats": () => ({ id: 7 }),
      "PUT /api/desk/chats/7/scope": () => ({ scope: [] }),
      "POST /api/desk/chats/7/uploads": () => upload({ status: "reading" }),
    });
    render(<MemoryRouter><DeskStart /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("checkbox", { name: /Acme Power/ }));
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf("a.pdf"), pdf("b.pdf")]);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/7"));
    const keys = calls.map((c) => c.key);
    expect(calls.find((c) => c.key === "PUT /api/desk/chats/7/scope")?.body).toEqual({ items: [{ kind: "company", ref: "acme" }] });
    expect(keys.indexOf("PUT /api/desk/chats/7/scope")).toBeLessThan(keys.indexOf("POST /api/desk/chats/7/uploads"));
    expect(keys.filter((k) => k === "POST /api/desk/chats/7/uploads")).toHaveLength(2);
  });

  it("keeps a refused file's reason for the chat and stays when the chat cannot be created", async () => {
    route({
      "GET /api/desk/companies*": () => ({ total: 0, items: [] }),
      "GET /api/desk/chats*": () => [],
      "POST /api/desk/chats": () => json({ detail: "Database is down." }, 503),
    });
    render(<MemoryRouter><DeskStart /></MemoryRouter>);
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf()]);
    expect(await screen.findByText("The chat could not be started: Database is down.")).toBeTruthy();
    expect(window.location.hash).toBe("");
  });

  it("opens the file chooser from the browse button", () => {
    route({ "GET /api/desk/companies*": () => ({ total: 0, items: [] }), "GET /api/desk/chats*": () => [] });
    const { container } = render(<MemoryRouter><DeskStart /></MemoryRouter>);
    const click = vi.spyOn(container.querySelector<HTMLInputElement>('input[type="file"]')!, "click");
    fireEvent.click(screen.getByRole("button", { name: "browse" }));
    expect(click).toHaveBeenCalled();
  });
});

describe("a chat's uploads", () => {
  const chatRoutes = (list: () => unknown) => ({
    "GET /api/desk/chats/7": () => chat,
    "GET /api/desk/chats/7/uploads": list,
    "GET /api/desk/companies*": () => ({ total: 1, items: [{ company_id: "acme", name: "Acme Power", reports: 0, reviewed_values: 0, risk_factors: 0, xbrl_first_year: null, xbrl_last_year: null }] }),
  });

  it("shows each upload's state and the 30-day line", async () => {
    route(chatRoutes(() => [upload({ id: 1, filename: "a.pdf", detected_company_id: "acme", detected_company_name: "Acme Power", detection: "name" }), upload({ id: 2, filename: "b.pdf" }), upload({ id: 3, filename: "c.pdf", status: "failed", error: "no text layer" })]));
    render(<DeskChat chatId="7" />);
    const section = await screen.findByRole("region", { name: "Uploads" });
    expect(within(section).getByText("Company found: Acme Power")).toBeTruthy();
    expect(within(section).getByText("Company not found")).toBeTruthy();
    expect(within(section).getByText("Failed: no text layer")).toBeTruthy();
    expect(within(section).getAllByRole("button", { name: "Save to the company" })).toHaveLength(2);
    expect(within(section).getByText("Uploads stay with this chat for 30 days. Save them to the company to keep them.")).toBeTruthy();
  });

  it("shows a refused file with the API's reason, and reads the chat again so its scope holds the upload", async () => {
    const calls = route({ ...chatRoutes(() => []), "POST /api/desk/chats/7/uploads": () => json({ detail: "Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded." }, 415) });
    render(<DeskChat chatId="7" />);
    await screen.findByRole("group", { name: "Upload documents" });
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf("a.txt")]);
    const section = await screen.findByRole("region", { name: "Uploads" });
    expect(within(section).getByText("a.txt")).toBeTruthy();
    expect(within(section).getByText("Only PDF, Word (.docx) or Excel (.xlsx) files can be uploaded.")).toBeTruthy();
    expect(calls.filter((c) => c.key === "GET /api/desk/chats/7")).toHaveLength(2);
  });

  it("saves with an empty body and then shows where it was saved", async () => {
    const calls = route({ ...chatRoutes(() => [upload()]), "POST /api/desk/chats/7/uploads/1/save": () => upload({ saved_company_id: "acme", saved_company_name: "Acme Power" }) });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "Save to the company" }));
    expect(await screen.findByText("Saved to Acme Power")).toBeTruthy();
    expect(calls.find((c) => c.key === "POST /api/desk/chats/7/uploads/1/save")?.body).toEqual({});
    expect(screen.queryByRole("button", { name: "Save to the company" })).toBeNull();
  });

  it("asks for the company when the server cannot pick one, then saves under the one chosen", async () => {
    let saves = 0;
    const calls = route({
      ...chatRoutes(() => [upload()]),
      "POST /api/desk/chats/7/uploads/1/save": () => (saves++ === 0 ? json({ detail: "Pick the company to save this report under." }, 422) : upload({ saved_company_id: "acme", saved_company_name: "Acme Power" })),
    });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "Save to the company" }));
    expect((await screen.findByText("Pick the company to save this report under.")).className).not.toContain("error-text");
    fireEvent.change(screen.getByRole("searchbox", { name: "Find the company" }), { target: { value: "acm" } });
    fireEvent.click(await screen.findByRole("button", { name: "Acme Power" }));
    expect(await screen.findByText("Saved to Acme Power")).toBeTruthy();
    expect(calls.filter((c) => c.key === "POST /api/desk/chats/7/uploads/1/save").at(-1)?.body).toEqual({ company_id: "acme" });
    expect(calls.some((c) => c.key === "GET /api/desk/companies?q=acm&limit=8&registry=true")).toBe(true);
  });

  it("reads the list every 2 seconds while an upload is being read, and stops once it is ready", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const calls = route(chatRoutes(() => [upload({ status: n++ === 0 ? "reading" : "ready" })]));
    render(<DeskChat chatId="7" />);
    await screen.findByText("Reading");
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByText("Ready");
    const reads = () => calls.filter((c) => c.key === "GET /api/desk/chats/7/uploads").length;
    const seen = reads();
    expect(seen).toBe(2);
    await vi.advanceTimersByTimeAsync(5000);
    expect(reads()).toBe(seen);
  });

  it("keeps a company picked but not yet asked about when a file is dropped", async () => {
    let dropped = false;
    route({
      ...chatRoutes(() => []),
      "GET /api/desk/chats/7": () => ({ ...chat, scope: dropped ? [{ kind: "upload", ref: "5", label: "report.pdf" }] : [] }),
      "POST /api/desk/chats/7/uploads": () => { dropped = true; return upload({ id: 5, filename: "report.pdf" }); },
    });
    render(<DeskChat chatId="7" />);
    fireEvent.click(await screen.findByRole("button", { name: "+ Saved company" }));
    fireEvent.click(await screen.findByRole("button", { name: "Acme Power" }));
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf("report.pdf")]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Remove report.pdf" })).toBeTruthy());
    expect(screen.getByRole("button", { name: "Remove Acme Power" })).toBeTruthy();
  });

  it("says that files are being sent while they upload", async () => {
    let finish: () => void = () => {};
    route({ ...chatRoutes(() => []), "POST /api/desk/chats/7/uploads": () => upload() });
    const sent = new Promise<void>((r) => { finish = r; });
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") await sent;
      return real(input, init);
    }));
    render(<DeskChat chatId="7" />);
    await screen.findByRole("group", { name: "Upload documents" });
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf("a.pdf"), pdf("b.pdf")]);
    expect(await screen.findByText("Uploading 2 files…")).toBeTruthy();
    finish();
    await waitFor(() => expect(screen.queryByText("Uploading 2 files…")).toBeNull());
  });

  it("keeps polling after one failed list read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    route(chatRoutes(() => (++n === 2 ? json({ detail: "down" }, 503) : [upload({ status: n < 4 ? "reading" : "ready" })])));
    render(<DeskChat chatId="7" />);
    await screen.findByText("Reading");
    await vi.advanceTimersByTimeAsync(6500);
    expect(await screen.findByText("Ready")).toBeTruthy();
  });
});

describe("the Argus Overview's Research Desk card (slice 3)", () => {
  it("AC-43: dropping files on the card starts the chat and opens it", async () => {
    const calls = route({ "POST /api/desk/chats": () => ({ id: 7 }), "POST /api/desk/chats/7/uploads": () => upload({ status: "reading" }) });
    render(<DeskCard chats={[]} />);
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf("a.pdf"), pdf("b.pdf")]);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/7"));
    expect(calls.filter((c) => c.key === "POST /api/desk/chats/7/uploads")).toHaveLength(2);
  });

  it("shows why the chat could not be started and stays on the page", async () => {
    route({ "POST /api/desk/chats": () => json({ detail: "Database is down." }, 503) });
    render(<DeskCard chats={[]} />);
    dropOn(screen.getByRole("group", { name: "Upload documents" }), [pdf()]);
    expect(await screen.findByText("The chat could not be started: Database is down.")).toBeTruthy();
    expect(window.location.hash).toBe("");
  });

  it("AC-41: DeskStart puts the question typed on the card into its ask box and removes the key", async () => {
    route({ "GET /api/desk/companies*": () => ({ total: 0, items: [] }), "GET /api/desk/chats*": () => [] });
    sessionStorage.setItem("arp.desk.question", "Which utilities name a coal exit year?");
    render(<MemoryRouter><DeskStart /></MemoryRouter>);
    await waitFor(() => expect((screen.getByRole("textbox", { name: /Ask anything about the companies/ }) as HTMLInputElement).value).toBe("Which utilities name a coal exit year?"));
    expect(sessionStorage.getItem("arp.desk.question")).toBeNull();
  });
});
