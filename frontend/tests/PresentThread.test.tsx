// Present threads on the Agent screen (spec presentation-agent, slice 5): the Present composer mode, a Present
// thread's stream and stage, and Turn into a deck… from an ask, an exploration and a plan.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen as Screen } from "./AgentScreen";
import { useNeedsYouCount } from "../src/lib/useInbox";
import { ReportBuilder } from "../src/pages/ReportBuilder";
import { pickIn } from "./pick";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

type Handler = (body: unknown) => unknown;
type Call = { key: string; body: unknown };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Routes fetch by "METHOD path" (a `*` suffix matches a prefix); an unrouted call answers 404. */
function routeFetch(routes: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const url = req ? req.url : String(input);
    const u = new URL(url, "http://x");
    const key = `${req?.method ?? init.method ?? "GET"} ${u.pathname}${u.search}`;
    const raw = req ? await req.clone().text() : init.body;
    let body: unknown = raw;
    if (typeof raw === "string" && raw) try { body = JSON.parse(raw); } catch { /* not JSON */ }
    calls.push({ key, body });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 404);
    const out = await hit[1](body);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

const R = "rpt_1";
const manifest = (over: Record<string, unknown> = {}) => ({
  report_id: R, created_at: "2026-11-29T01:00:00Z", updated_at: "2026-11-29T01:00:00Z", status: "storyline_ready",
  title: "Q3 climate update", output_format: "house_deck", input_tokens: 1100, output_tokens: 220, output_files: [],
  has_deck: false, deck_edited_since_render: false, ...over,
});
const STORYLINE = {
  title: "Q3 climate update", subtitle: "", answer: "B leads A.", approved: false, figures: [{ label: "Total", value: "30" }],
  slides: [{ headline: "A and B compared", purpose: "compare", kicker: "" }, { headline: "How it works", purpose: "", kicker: "" }],
};
const SOURCES = {
  brief: "Slides on Q3 for the committee", run_refs: ["run_1"], datasets: [{ dataset_id: "aggregate_holdings_1", name: "aggregate_holdings_1", rows: 2 }], notes: "Source: ask a1\nScope 1 fell 12%",
  images: ["logo"], theme: "light",
};
const DECK_HTML = '<html><head></head><body><section class="slide" data-slide="0">One</section><section class="slide" data-slide="1">Two</section></body></html>';
const turn = (id: number, over: Record<string, unknown> = {}) => ({
  turn_id: id, user_id: "alice", message: `m${id}`, reply: "Done", status: "done", done: 0, total: 0, changed: [], not_changed: [],
  check_figures: [], error: null, created_at: `2026-11-29T01:0${id}:00Z`, ...over,
});
const row = (status: string) => ({
  report_id: R, title: "Q3 climate update", status, source_kind: "brief", source_id: null, has_deck: status === "completed",
  deck_edited_since_render: false, input_tokens: 0, output_tokens: 0, updated_at: "2026-11-29T01:00:00Z",
});

/** The routes every Agent render reads, plus `extra`. */
function agentRoutes(extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    "GET /api/plans": () => [],
    "GET /api/agent/turn-threads": () => [],
    "GET /api/agent/ask-threads": () => [],
    "GET /api/agent/explorations": () => [],
    "GET /api/agent/inbox": () => [],
    "GET /api/review/items/summary": () => ({ total: 0, by_kind: {}, value_runs: [] }),
    "GET /api/inbox": () => ({ you: [], waiting: [] }),
    "GET /api/ratings": () => [],
    "GET /api/stewardship/review-queue": () => ({ items: [] }),
    "GET /api/refine/threads": () => [],
    "GET /api/agent/presentations": () => [row("storyline_ready")],
    "GET /api/reports": () => ({ reports: [] }),
    "GET /api/reports/templates": () => ({ templates: [{ template_id: "t1", source_filename: "house.pptx", layouts: [] }] }),
    "GET /api/runs": () => ({ runs: [{ run_id: "run_9", run_type: "extraction", status: "completed", updated_at: "2026-11-29T00:00:00Z" }] }),
    ...extra,
  };
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} });
  // The Board reads theme colours through a 1x1 canvas, which jsdom does not draw.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    { fillStyle: "", fillRect: () => {}, getImageData: () => ({ data: [0, 0, 0, 255] }) } as unknown as CanvasRenderingContext2D);
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.scrollTo = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pane = (name: string) => within(screen.getByRole("tabpanel", { name }));
/** One line of the storyline. */
const line = (n: number) => screen.findByRole("textbox", { name: `Slide ${n}` });
/** The composer's form: the Presentation page's report builder has fields of the same names above it. */
const composer = () => within(screen.getByRole("form", { name: "Chat box" }));

describe("Present mode", () => {
  it("sends the brief with its settings and attachments, then opens the new thread (AC-1)", async () => {
    const calls = routeFetch(agentRoutes({
      "POST /api/reports/datasets/upload": () => ({ dataset_id: "q3", name: "q3", columns: [], rows: [] }),
      "POST /api/reports/images": () => ({ image_id: "img_1" }),
      "POST /api/agent/presentations": () => json({ report_id: R }, 202),
      [`GET /api/reports/${R}`]: () => manifest({ status: "pending" }),
      "GET /api/refine/*": () => [],
    }));
    render(<Screen initial={null} />);
    fireEvent.click(await screen.findByRole("button", { name: "Presentation" }));
    fireEvent.click(composer().getByRole("button", { name: "Options" }));
    await pickIn(composer().getByLabelText("Profile"), "executive");
    await pickIn(composer().getByLabelText("Purpose"), "review");
    await pickIn(composer().getByLabelText("Theme"), "dark");
    await pickIn(await composer().findByLabelText("Template"), /house/);
    await pickIn(await composer().findByLabelText("Run"), /run_9/);
    const files = composer().getByLabelText("Files (CSV, XLSX, PNG, JPEG)");
    fireEvent.change(files, { target: { files: [new File(["a,b"], "q3.csv"), new File(["x"], "My Logo.png")] } });
    await screen.findByText("My-logo".toLowerCase());
    fireEvent.change(files, { target: { files: [new File(["x"], "notes.txt")] } });
    expect(await screen.findByText("notes.txt: attach a CSV, XLSX, PNG or JPEG file.")).toBeTruthy();
    fireEvent.change(composer().getByLabelText("Presentation brief"), { target: { value: "Q3 climate update" } });
    fireEvent.click(composer().getByRole("button", { name: "Draft storyline" }));
    await waitFor(() => expect(screen.getByTestId("sel").textContent).toBe(`presentation:${R}`));
    const post = calls.find((c) => c.key === "POST /api/agent/presentations")!;
    expect(post.body).toEqual({
      profile: "executive", purpose: "review", theme: "dark", template_id: "t1", prompt: "Q3 climate update",
      run_refs: [{ kind: "run", ref_id: "run_9" }], datasets: [{ dataset_id: "q3", name: "q3", columns: [], rows: [] }],
      images: [{ image_id: "img_1", name: "my-logo", alt: "" }],
    });
    expect(await screen.findByText("ARP is reading the sources and drafting the storyline.")).toBeTruthy();
  });

  it("removes attachments, and a viewer gets the chat box switched off", async () => {
    routeFetch(agentRoutes({
      "POST /api/reports/datasets/upload": () => ({ dataset_id: "q3", name: "q3", columns: [], rows: [] }),
      "POST /api/reports/images": () => ({ image_id: "img_1" }),
    }));
    const attached = () => within(composer().getByRole("list", { name: "Attached" })).getAllByRole("listitem").map((li) => li.textContent);
    const { unmount } = render(<Screen initial={null} />);
    fireEvent.click(await screen.findByRole("button", { name: "Presentation" }));
    fireEvent.click(composer().getByRole("button", { name: "Options" }));
    await pickIn(await composer().findByLabelText("Run"), /run_9/);
    expect(attached()).toEqual(["run_9Completed run"]);
    const files = composer().getByLabelText("Files (CSV, XLSX, PNG, JPEG)");
    fireEvent.change(files, { target: { files: [new File(["a,b"], "q3.csv"), new File(["x"], "Logo.png")] } });
    expect((composer().getByRole("button", { name: "Remove run_9" }) as HTMLButtonElement).disabled).toBe(true); // else the end of the upload brings it back
    await waitFor(() => expect(attached()).toEqual(["run_9Completed run", "q3Table", "logoImage"]));
    fireEvent.click(composer().getByRole("button", { name: "Remove run_9" }));
    fireEvent.click(composer().getByRole("button", { name: "Remove q3" }));
    expect(attached()).toEqual(["logoImage"]);
    fireEvent.click(composer().getByRole("button", { name: "Remove logo" }));
    expect(screen.queryByRole("list", { name: "Attached" })).toBeNull();
    unmount();
    render(<Screen initial={null} canAsk={false} />);
    await screen.findByPlaceholderText("You can read this chat. Asking needs the analyst role."); // the box stays where it is, but takes nothing
    for (const b of composer().getAllByRole("button")) expect((b as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("list", { name: "Example questions" })).toBeNull();
  });
});

describe("a presentation", () => {
  const fold = (name: string | RegExp) => fireEvent.click(pane("Steps").getByText(name));
  const send = (name: string, text: string) => {
    fireEvent.change(screen.getByLabelText("Instruction"), { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name }));
  };

  it("with a storyline: its lines, steps and sources, a change in words, undo and the approval (AC-2, AC-24b)", async () => {
    let status = "storyline_ready";
    const calls = routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest({ status }),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [turn(1, { changed: [2], not_changed: [{ id: 7, reason: "No slide 7" }] })],
      [`GET /api/refine/deck/${R}/turns`]: () => [],
      [`POST /api/refine/storyline/${R}/turns`]: () => json({ turn_id: 2 }, 202),
      [`POST /api/refine/storyline/${R}/undo`]: () => json({ detail: "Nothing to undo." }, 409),
      [`POST /api/reports/${R}/storyline/approve`]: () => { status = "completed"; return manifest({ status }); },
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText("Slides on Q3 for the committee")).toBeTruthy(); // the brief
    const inList = within(screen.getByRole("complementary", { name: "Agent ARP" })).getByRole("link", { name: /Q3 climate update/ });
    expect(within(inList).getByRole("img", { name: "Waiting for you" })).toBeTruthy();
    expect(await line(1)).toHaveProperty("value", "A and B compared");
    expect(await line(2)).toHaveProperty("value", "How it works");
    expect(screen.getByText("B leads A.")).toBeTruthy();
    expect(screen.getByText("Changed: Slide 2")).toBeTruthy();
    expect(screen.getByText("Not changed: Slide 7 (No slide 7)")).toBeTruthy();
    expect(pane("Steps").getByText("Your approval")).toBeTruthy();
    fold("Record");
    expect(await pane("Steps").findByText("1,320 tokens")).toBeTruthy();
    for (const title of ["run_1", "Holdings", "logo", "What ARP read for the slides"]) expect(pane("Sources").getByText(title)).toBeTruthy();
    expect(pane("Sources").getByText("Table, 2 rows")).toBeTruthy();
    fireEvent.click(pane("Sources").getByText("What ARP read for the slides"));
    expect(pane("Sources").getByText(/Source: ask a1/)).toBeTruthy();
    send("Change storyline", "sharpen slide 2");
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/refine/storyline/${R}/turns`)).toBe(true));
    expect(calls.find((c) => c.key === `POST /api/refine/storyline/${R}/turns`)!.body).toEqual({
      message: "sharpen slide 2", history: [{ message: "m1", reply: "Done" }],
    });
    await waitFor(() => expect(screen.getByRole("button", { name: "Undo last change" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("button", { name: "Undo last change" }));
    expect(await screen.findByText("Nothing to undo.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve and build" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/reports/${R}/storyline/approve`)).toBe(true));
  });

  it("while the slides are built the chat box says so and is not changing anything; an unknown presentation has no such line", async () => {
    let built = () => {};
    routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest(),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [], [`GET /api/refine/deck/${R}/turns`]: () => [],
      [`POST /api/reports/${R}/storyline/approve`]: () => new Promise((r) => { built = () => r(manifest({ status: "rendering" })); }),
    }));
    const { unmount } = render(<Screen initial={{ kind: "presentation", id: R }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve and build" }));
    expect(await screen.findByText("ARP is building the slides. You can change them after that.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Instruction"), { target: { value: "shorter" } });
    expect(screen.getByRole("button", { name: "Change slides" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Change slides" }).getAttribute("aria-busy")).toBe("false");
    built();
    unmount();
    routeFetch(agentRoutes({ [`GET /api/reports/${R}`]: () => json({ detail: "Report not found" }, 404),
      [`GET /api/refine/storyline/${R}/turns`]: () => [], [`GET /api/refine/deck/${R}/turns`]: () => [] }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText(/Report not found/)).toBeTruthy();
    expect(screen.queryByText("ARP is drafting the storyline.")).toBeNull();
  });

  it("a discarded draft stays away when its answer arrives late, and the address lets go of it", async () => {
    const draft = manifest({ output_format: "pptx", status: "plan_ready", title: "My draft" });
    let reports = [draft];
    let arrive = () => {};
    const opened = vi.fn();
    routeFetch(agentRoutes({
      "GET /api/agent/presentations": () => [],
      "GET /api/reports": () => ({ reports }),
      [`GET /api/reports/${R}`]: () => new Promise((r) => { arrive = () => r(draft); }),
      [`GET /api/reports/${R}/plan`]: () => ({ title: "My draft", subtitle: "", sections: [], executive_summary: "" }),
      [`DELETE /api/reports/${R}`]: () => { reports = []; return new Response(null, { status: 204 }); },
    }));
    render(<ReportBuilder openId={R} onOpen={opened} onSelection={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    fireEvent.click(within(screen.getByRole("alertdialog", { name: "Discard this draft?" })).getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(opened).toHaveBeenCalledWith(null));
    await act(async () => { arrive(); await new Promise((r) => setTimeout(r, 30)); });
    expect(screen.queryByRole("heading", { name: "3. Review & render" })).toBeNull();
  });

  it("the left pane lists an RFP with undecided answers under Waiting for you; a viewer has nothing to decide", async () => {
    routeFetch(agentRoutes({ "GET /api/rfp/projects": () => [{ id: 7, investor: "Nordic Fund", run_status: "done", question_count: 14, decided_count: 9 }] }));
    const { unmount } = render(<Screen initial={null} />);
    const link = await screen.findByRole("link", { name: /Nordic Fund/ });
    expect(link.getAttribute("href")).toBe("#/agent?mode=rfp&project=7");
    expect(link.getAttribute("title")).toBe("Decide 5 RFP answers: Nordic Fund");
    unmount();
    const open = render(<Screen initial={null} search="?mode=rfp&project=7" />);
    expect((await screen.findByRole("link", { name: /Nordic Fund/ })).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "RFP answers" }).getAttribute("aria-current")).toBeNull(); // one row is the open one
    open.unmount();
    render(<Screen initial={null} canAsk={false} />);
    await screen.findByRole("link", { name: /Q3/ });
    expect(screen.queryByRole("link", { name: /Nordic Fund/ })).toBeNull();
  });

  it("a storyline that gets ready while the person watches is at once among what waits for them", async () => {
    let status = "planning";
    routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest({ status }),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [], [`GET /api/refine/deck/${R}/turns`]: () => [],
      "GET /api/agent/inbox": () => (status === "planning" ? [] : [{ kind: "storyline_review", report_id: R, plan_id: null, seq: null, exploration_id: null, title: "Review storyline: Q3", href: `#/agent/presentation/${R}` }]),
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText("ARP is drafting the storyline.")).toBeTruthy(); // under the chat box
    expect(await screen.findByText("Nothing is waiting.")).toBeTruthy();
    status = "storyline_ready";
    await screen.findByText("Slides wait for your approval.", undefined, { timeout: 4500 });
    expect(await screen.findByRole("link", { name: /Review storyline: Q3/ })).toBeTruthy(); // without waiting for the list's own refresh
  });

  it("saves a line changed in place, a new and a removed slide, and builds only what is saved", async () => {
    let stored: { slides: { headline: string }[] } = STORYLINE;
    let refuse = false;
    const calls = routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest(),
      [`GET /api/reports/${R}/storyline`]: () => stored,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      "GET /api/refine/*": () => [],
      [`PUT /api/reports/${R}/storyline`]: (body) => (refuse ? json({ detail: "Storyline: too long" }, 422) : (stored = body as typeof stored)),
      [`POST /api/reports/${R}/storyline/approve`]: () => manifest({ status: "rendering" }),
    }));
    const puts = () => calls.filter((c) => c.key.startsWith("PUT ")).map((c) => (c.body as typeof stored).slides.map((s) => s.headline));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    fireEvent.focus(await line(1));
    fireEvent.change(await line(1), { target: { value: "B leads A by 10" } });
    fireEvent.blur(await line(1));
    await waitFor(() => expect(puts()).toEqual([["B leads A by 10", "How it works"]]));
    fireEvent.blur(await line(1)); // nothing new, nothing sent
    fireEvent.click(screen.getByRole("button", { name: "Add a slide" }));
    fireEvent.focus(await line(3));
    fireEvent.change(await line(3), { target: { value: "Next steps" } });
    fireEvent.blur(await line(3));
    await waitFor(() => expect(puts().at(-1)).toEqual(["B leads A by 10", "How it works", "Next steps"]));
    fireEvent.click(screen.getByRole("button", { name: "Remove slide 2" }));
    await waitFor(() => expect(puts().at(-1)).toEqual(["B leads A by 10", "Next steps"]));
    expect(puts()).toHaveLength(3);
    expect(screen.getByText("Build these 2 slides?")).toBeTruthy();
    refuse = true;
    fireEvent.focus(await line(2));
    fireEvent.change(await line(2), { target: { value: "Next" } });
    fireEvent.blur(await line(2));
    fireEvent.click(screen.getByRole("button", { name: "Approve and build" }));
    expect(await screen.findByText(/Your last change to the storyline was not saved: .*Storyline: too long/)).toBeTruthy();
    expect(calls.some((c) => c.key.endsWith("/approve"))).toBe(false);
    refuse = false;
    fireEvent.focus(await line(2));
    fireEvent.blur(await line(2));
    fireEvent.click(screen.getByRole("button", { name: "Approve and build" }));
    await waitFor(() => expect(calls.some((c) => c.key.endsWith("/approve"))).toBe(true));
    expect(puts().at(-1)).toEqual(["B leads A by 10", "Next"]);
  });

  it("gives an emptied line its words back, saves a line when the page goes, and waits while an instruction is on its way", async () => {
    let answer: (r: Response) => void = () => undefined;
    const calls = routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest(),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      "GET /api/refine/*": () => [],
      [`PUT /api/reports/${R}/storyline`]: (body) => body,
      [`POST /api/refine/storyline/${R}/turns`]: () => new Promise<Response>((done) => { answer = done; }),
    }));
    const puts = () => calls.filter((c) => c.key.startsWith("PUT ")).map((c) => (c.body as typeof STORYLINE).slides.map((s) => s.headline));
    const { unmount } = render(<Screen initial={{ kind: "presentation", id: R }} />);
    const first = await line(1) as HTMLTextAreaElement;
    const words = first.value;
    fireEvent.focus(first);
    fireEvent.change(first, { target: { value: "" } });
    fireEvent.blur(first);
    expect(await line(1)).toHaveProperty("value", words);
    expect(puts()).toEqual([]);

    fireEvent.change(screen.getByRole("textbox", { name: "Instruction" }), { target: { value: "make it shorter" } });
    fireEvent.click(screen.getByRole("button", { name: "Change storyline" }));
    await waitFor(async () => expect(await line(1)).toHaveProperty("disabled", true));
    answer(json({ detail: "busy" }, 409));
    await waitFor(async () => expect(await line(1)).toHaveProperty("disabled", false));

    fireEvent.focus(await line(1));
    fireEvent.change(await line(1), { target: { value: "Typed, then Back" } });
    unmount();
    await waitFor(() => expect(puts()).toEqual([["Typed, then Back", "How it works"]]));
  });

  it("with slides: a remark opens its slide, Ask ARP to fix it fills the chat box, files and undo (AC-22, AC-23, AC-29)", async () => {
    let edited = true;
    const calls = routeFetch(agentRoutes({
      "GET /api/agent/presentations": () => [row("completed")],
      [`GET /api/reports/${R}`]: () => manifest({ status: "completed", has_deck: true, deck_edited_since_render: edited }),
      [`GET /api/reports/${R}/storyline`]: () => ({ ...STORYLINE, approved: true }),
      [`GET /api/reports/${R}/deck/html`]: () => new Response(DECK_HTML),
      [`GET /api/reports/${R}/findings`]: () => ({ findings: [{ slide: 1, stage: "lint", rule: "exclamation", message: "No exclamation marks" }, { slide: 0, stage: "qa", rule: "x", message: "Tight" }] }),
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      [`GET /api/refine/storyline/${R}/turns`]: () => [turn(1)],
      [`GET /api/refine/deck/${R}/turns`]: () => [turn(2, { changed: [1], check_figures: [2] }), turn(3, { status: "failed", error: "Model down" }), turn(4, { status: "undone" })],
      [`POST /api/reports/${R}/render`]: () => { edited = false; return manifest({ status: "completed", has_deck: true }); },
      [`GET /api/reports/${R}/download?file=output.pptx`]: () => json({ detail: "Slide 2 needs review" }, 409),
      [`POST /api/reports/${R}/slides/2/approve`]: () => ({}),
      [`GET /api/reports/${R}/download?file=output.pdf`]: () => new Response("pdf"),
      [`POST /api/refine/deck/${R}/undo`]: () => ({ id: 2, status: "undone" }),
    }));
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByRole("button", { name: "Download PowerPoint" })).toBeTruthy();
    expect(screen.getByText("Check figures: Slide 2")).toBeTruthy();
    expect(screen.getByText("Model down")).toBeTruthy();
    expect(screen.getByText("You undid this change.")).toBeTruthy();
    fold("Record");
    expect((await pane("Steps").findByRole("link", { name: "Open in Report Builder" })).getAttribute("href")).toBe(`#/agent?mode=presentation&id=${R}`);
    fold("Remarks on the slides (2)");
    expect(await pane("Steps").findByRole("heading", { name: "Wording" })).toBeTruthy();
    fireEvent.click(pane("Steps").getByRole("button", { name: "Slide 2" }));
    expect((await screen.findByRole("button", { name: "Slide 2", current: true }))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ask ARP to fix it" }));
    expect((screen.getByLabelText("Instruction") as HTMLTextAreaElement).value).toBe("Fix slide 2: No exclamation marks");
    fireEvent.click(screen.getByRole("button", { name: "Download PowerPoint" }));
    fireEvent.click(await screen.findByRole("button", { name: "Accept slide 2" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/reports/${R}/slides/2/approve`)).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(calls.some((c) => c.key === `GET /api/reports/${R}/download?file=output.pdf`)).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Update the files" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Update the files" })).toBeNull());
    fireEvent.click(pane("Steps").getByRole("button", { name: "Build the files again" }));
    await waitFor(() => expect(calls.filter((c) => c.key === `POST /api/reports/${R}/render`).length).toBe(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Undo last change" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("button", { name: "Undo last change" }));
    await waitFor(() => expect(calls.some((c) => c.key === `POST /api/refine/deck/${R}/undo`)).toBe(true));
  });

  it("shows a failed report's error, and a closed chat box", async () => {
    routeFetch(agentRoutes({
      "GET /api/agent/presentations": () => json({ detail: "down" }, 500),
      [`GET /api/reports/${R}`]: () => manifest({ status: "failed", error: "Gathering failed" }),
      [`GET /api/agent/presentations/${R}`]: () => SOURCES,
      "GET /api/refine/*": () => [],
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    expect(await screen.findByText("Gathering failed")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Change storyline" }) as HTMLButtonElement; // closed, not "Changing…"
    expect(button.disabled).toBe(true);
    expect(await screen.findByText(/Some chats could not be loaded/)).toBeTruthy();
    expect(pane("Steps").getByText("No presentation")).toBeTruthy();
  });

  it("refuses a storyline turn with the API's detail", async () => {
    routeFetch(agentRoutes({
      [`GET /api/reports/${R}`]: () => manifest(),
      [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
      [`GET /api/agent/presentations/${R}`]: () => json({ detail: "x" }, 404),
      "GET /api/refine/*": () => [],
      [`POST /api/refine/storyline/${R}/turns`]: () => json({ detail: "A change is already running on this document." }, 409),
    }));
    render(<Screen initial={{ kind: "presentation", id: R }} />);
    await line(1);
    expect(pane("Sources").getByText("No sources yet. They appear with the answer.")).toBeTruthy();
    send("Change storyline", "x");
    expect(await screen.findByText("A change is already running on this document.")).toBeTruthy();
  });
});

describe("Make a presentation", () => {
  const started = { "POST /api/agent/presentations": () => json({ report_id: R }, 202), [`GET /api/reports/${R}`]: () => manifest({ status: "pending" }), "GET /api/refine/*": () => [] };
  const exploration = {
    id: "e1", question: "Which holdings lack a plan?", status: "done", label: "accepted", accepted_at: "2026-11-29T00:00:00Z", accepted_by: "alice", code: "x = 1", result: [],
    tool_calls: [], narrative: null, narrative_unverified: [], created_at: "2026-11-29T00:00:00Z", source_ask: null, miniapp_html: null,
  };
  const plan = {
    id: "p1", brief: "Board pack", status: "done", version: 1, script: '{"steps": [\n{"id": "u", "kind": "universe_build", "args": {}}]}\n', dry_run: [], calls: [], previous_scripts: [],
    approved_by: null, approved_at: null, created_at: "2026-11-29T00:00:00Z", source_ask: null, source_exploration_id: null,
  };
  const routes = () => agentRoutes({ ...started, "GET /api/agent/explorations/e1": () => exploration, "GET /api/plans/p1": () => plan });

  it("fills the chat box from an accepted calculation and from a done plan, and sends where it came from (AC-21)", async () => {
    const calls = routeFetch(routes());
    const posts = () => calls.filter((c) => c.key === "POST /api/agent/presentations").map((c) => c.body);
    for (const [initial, prompt] of [[{ kind: "exploration", id: "e1" }, "Slides on: Which holdings lack a plan?"], [{ kind: "plan", id: "p1" }, "Slides on: Board pack"]] as const) {
      const { unmount } = render(<Screen initial={initial} />);
      fireEvent.click(await screen.findByRole("button", { name: "Make a presentation" }));
      expect((screen.getByLabelText("Presentation brief") as HTMLTextAreaElement).value).toBe(prompt); // to read and change before it is sent
      expect(posts().at(-1)).not.toMatchObject({ prompt });
      fireEvent.click(composer().getByRole("button", { name: "Draft storyline" }));
      await waitFor(() => expect(screen.getByTestId("sel").textContent).toBe(`presentation:${R}`));
      expect(posts().at(-1)).toMatchObject({ prompt, source: initial });
      unmount();
    }
  });

  it("a brief typed by hand names no source", async () => {
    const calls = routeFetch(routes());
    render(<Screen search="?mode=presentation" />);
    fireEvent.change(await screen.findByLabelText("Presentation brief"), { target: { value: "Q3" } });
    fireEvent.click(composer().getByRole("button", { name: "Draft storyline" }));
    await waitFor(() => expect(calls.some((c) => c.key === "POST /api/agent/presentations")).toBe(true));
    expect(calls.find((c) => c.key === "POST /api/agent/presentations")!.body).not.toHaveProperty("source");
  });

  it("keeps the stored steps of a plan one click away, read-only and numbered, and the change only after a re-plan (AC-20, AC-21)", async () => {
    routeFetch(routes());
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    const pane = () => within(screen.getByRole("tabpanel", { name: "Steps" }));
    fireEvent.click(await pane().findByText("Steps as ARP stores them"));
    const pre = await screen.findByLabelText("Plan steps, read-only");
    expect(pre.textContent).toContain('"kind": "universe_build"');
    expect(pre.querySelectorAll(".agent-ln")).toHaveLength(2);
    expect(pane().queryByText("What the new steps changed")).toBeNull();
  });

  it("shows a calculation's code in the Steps pane", async () => {
    routeFetch(routes());
    render(<Screen initial={{ kind: "exploration", id: "e1" }} />);
    expect((await screen.findByLabelText("The code of the calculation")).textContent).toBe("x = 1");
  });
});

it("Report Builder opens the report named in the address", async () => {
  const calls = routeFetch({
    "GET /api/reports/templates": () => ({ templates: [] }),
    "GET /api/reports": () => ({ reports: [] }),
    "GET /api/agent/presentations": () => [],
    [`GET /api/reports/${R}`]: () => manifest({ status: "completed", has_deck: true }),
    [`GET /api/reports/${R}/storyline`]: () => STORYLINE,
    [`GET /api/reports/${R}/findings`]: () => ({ findings: [] }),
    "GET *": () => ({}),
  });
  render(<ReportBuilder openId={R} onOpen={() => undefined} onSelection={() => undefined} />);
  await waitFor(() => expect(calls.some((c) => c.key === `GET /api/reports/${R}`)).toBe(true));
});

describe("Agent screen polling (spec frontend-polling)", () => {
  it("re-reads the Inbox count when a running plan moves on, not on every poll (AC-22)", async () => {
    const call = (status: string) => ({ seq: 1, kind: "extraction", params: {}, status, run_id: "r1", result_ref: null });
    let plan = {
      id: "p1", brief: "Board pack", status: "running", version: 1, script: "{}", dry_run: [{ seq: 1, kind: "extraction", params: {}, depends_on: null }], calls: [call("running")], previous_scripts: [],
      approved_by: "alice", approved_at: "2026-11-29T00:00:00Z", created_at: "2026-11-29T00:00:00Z", source_ask: null, source_exploration_id: null,
    };
    const calls = routeFetch(agentRoutes({ "GET /api/plans/p1": () => plan }));
    const count = (key: string) => calls.filter((c) => c.key === key).length;
    const Badge = () => <span>{useNeedsYouCount()}</span>; // the rail's badge
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<><Badge /><Screen initial={{ kind: "plan", id: "p1" }} /></>);
      await screen.findByText("Running");
      await waitFor(() => expect(count("GET /api/inbox")).toBeGreaterThan(0));
      await act(() => vi.advanceTimersByTimeAsync(500));
      const before = count("GET /api/inbox");
      const polls = count("GET /api/plans/p1");
      await act(() => vi.advanceTimersByTimeAsync(3100));
      expect(count("GET /api/plans/p1")).toBeGreaterThan(polls);
      expect(count("GET /api/inbox")).toBe(before);
      plan = { ...plan, status: "awaiting_review", calls: [call("awaiting_review")] };
      await act(() => vi.advanceTimersByTimeAsync(3100));
      expect(await screen.findByText("Your review")).toBeTruthy();
      expect(count("GET /api/inbox")).toBe(before + 1);
    } finally {
      vi.useRealTimers();
    }
  });
});
