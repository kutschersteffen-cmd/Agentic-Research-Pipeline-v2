// walkthrough-pages slice 2: the PDF page viewer (spec item 12).
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { PdfPageView } from "../src/components/PdfPageView";
import { ZOOM } from "../src/lib/pageZoom";

vi.mock("../src/api/client", async (orig) => ({
  ...(await orig<typeof import("../src/api/client")>()),
  fetchFile: vi.fn(async () => ({ blob: new Blob(["x"], { type: "image/png" }), filename: null })),
}));

const RAW = "http://x/api/documents/c1/sustainability_report/r.pdf/raw";

/** The viewer with its page and zoom held by a parent, as ArgusSource and the walkthrough hold them. */
function Held({ pages = 3, thumbs = [2, 3], mark, start = 2 }: { pages?: number | null; thumbs?: number[]; mark?: string; start?: number }) {
  const [page, setPage] = useState(start);
  const [zoom, setZoom] = useState(ZOOM.start);
  return <PdfPageView rawUrl={RAW} page={page} pages={pages} onPage={setPage} zoom={zoom} onZoom={setZoom} mark={mark} thumbs={thumbs} />;
}
const viewer = () => screen.getByRole("region", { name: "Page viewer" });
const bar = () => viewer().querySelector(".source-pagebar-page")?.textContent;

beforeEach(() => {
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
  vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [{ l: 0.1, t: 0.1, r: 0.5, b: 0.2 }] });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("PdfPageView", () => {
  it("shows the page image with its number, boxes over it and the bar", async () => {
    render(<Held mark="Capex 120" />);
    expect(await within(viewer()).findAllByRole("img", { name: "Page 2" })).not.toHaveLength(0);
    fireEvent.load(viewer().querySelector(".source-page-img")!);
    await waitFor(() => expect(viewer().querySelectorAll(".source-page-box")).toHaveLength(1));
    expect(bar()).toBe("p. 2 / 3");
    expect(api.documentPageBoxes).toHaveBeenCalledWith(RAW, 2, "Capex 120");
  });

  it("writes the page alone while the page count is unknown", () => {
    render(<Held pages={null} thumbs={[]} />);
    expect(bar()).toBe("p. 2");
    expect(screen.getByRole("button", { name: "Next page" }).hasAttribute("disabled")).toBe(false);
  });

  it("turns pages with the buttons and the thumbnails, never past the first or last page", async () => {
    render(<Held start={1} />);
    expect(screen.getByRole("button", { name: "Previous page" }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(bar()).toBe("p. 2 / 3");
    fireEvent.click(screen.getByRole("button", { name: "Page 3" }));
    expect(bar()).toBe("p. 3 / 3");
    expect(screen.getByRole("button", { name: "Next page" }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByRole("button", { name: "Page 3" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: "Page 2" }).getAttribute("aria-current")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Previous page" }));
    expect(bar()).toBe("p. 2 / 3");
  });

  it("zooms from 110 % in steps of 10 between 50 % and 200 %", () => {
    render(<Held />);
    for (let i = 0; i < 9; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByText("200 %")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Zoom in" }).hasAttribute("disabled")).toBe(true);
    for (let i = 0; i < 15; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(screen.getByText("50 %")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Zoom out" }).hasAttribute("disabled")).toBe(true);
  });

  it("turns the page with the arrow keys on the viewer, not in a field and not past the ends", () => {
    render(<Held />);
    fireEvent.keyDown(viewer(), { key: "ArrowRight" });
    expect(bar()).toBe("p. 3 / 3");
    fireEvent.keyDown(viewer(), { key: "ArrowRight" });
    expect(bar()).toBe("p. 3 / 3");
    fireEvent.keyDown(screen.getByRole("button", { name: "Zoom in" }), { key: "ArrowLeft" });
    expect(bar()).toBe("p. 2 / 3");
    const field = document.createElement("input");
    viewer().appendChild(field);
    fireEvent.keyDown(field, { key: "ArrowLeft" });
    expect(bar()).toBe("p. 2 / 3");
  });

  it("lists at most 20 thumbnails, ascending, without duplicates, as lazy small images", () => {
    render(<Held pages={40} thumbs={[...Array.from({ length: 30 }, (_, i) => 30 - i), 5, 5]} />);
    const strip = [...viewer().querySelectorAll(".pdf-view-strip button")].map((b) => b.getAttribute("aria-label"));
    expect(strip).toEqual(Array.from({ length: 20 }, (_, i) => `Page ${i + 1}`));
  });

  it("asks for the boxes 300 ms after the mark last changed and drops an answer for an older mark", async () => {
    vi.useFakeTimers();
    let answerFirst: (v: { boxes: never[] }) => void = () => {};
    const spy = vi.spyOn(api, "documentPageBoxes").mockImplementationOnce(() => new Promise((r) => (answerFirst = r))).mockResolvedValue({ boxes: [{ l: 0, t: 0, r: 1, b: 1 }] });
    const { rerender } = render(<PdfPageView rawUrl={RAW} page={2} pages={3} onPage={() => {}} zoom={110} onZoom={() => {}} mark="old" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(299); });
    expect(spy).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(spy).toHaveBeenCalledTimes(1);
    rerender(<PdfPageView rawUrl={RAW} page={2} pages={3} onPage={() => {}} zoom={110} onZoom={() => {}} mark="new" />);
    await act(async () => { answerFirst({ boxes: [] }); }); // the answer for "old" comes late and is ignored
    expect(screen.queryByText("The text could not be located on this page image.")).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(300); });
    expect(spy).toHaveBeenLastCalledWith(RAW, 2, "new");
  });

  it("opens a narrow window at the zoom where the marked line fills it, and marks the number only in that line", async () => {
    const at = (l: number, t: number, r: number) => ({ l, t, r, b: t + 0.02 });
    vi.spyOn(api, "documentPageBoxes").mockImplementation(async (_url, _page, text) => ({ boxes: text === "row" ? [at(0.6, 0.5, 0.9)] : [at(0.2, 0.1, 0.3), at(0.8, 0.5, 0.9)] }));
    const onZoom = vi.fn();
    render(<PdfPageView rawUrl={RAW} page={2} pages={3} onPage={() => {}} zoom={110} onZoom={onZoom} mark="row" value="61.4" fitMark />);
    await within(viewer()).findAllByRole("img", { name: "Page 2" });
    fireEvent.load(viewer().querySelector(".source-page-img")!);
    await waitFor(() => expect(document.querySelectorAll(".source-page-box.is-value")).toHaveLength(1));
    expect(document.querySelectorAll(".source-page-box.is-line")).toHaveLength(1);
    await waitFor(() => expect(onZoom).toHaveBeenCalledWith(200)); // 0.6 of the page's width over a line of 0.3
  });

  it("opens a page-wide quote large enough to read in a narrow window, and a page-wide row with its number in view", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(350);
    vi.spyOn(api, "documentPageBoxes").mockImplementation(async () => ({ boxes: [{ l: 0.1, t: 0.5, r: 0.9, b: 0.52 }] }));
    for (const [value, zoom] of [[undefined, 160], ["61.4", 100]] as const) {
      const onZoom = vi.fn();
      render(<PdfPageView rawUrl={RAW} page={2} pages={3} onPage={() => {}} zoom={110} onZoom={onZoom} mark="row" value={value} fitMark />);
      await within(viewer()).findAllByRole("img", { name: "Page 2" });
      fireEvent.load(viewer().querySelector(".source-page-img")!);
      await waitFor(() => expect(onZoom).toHaveBeenLastCalledWith(zoom));
      cleanup();
    }
  });

  it("scrolls to the number, not to the first line of a long quote", async () => {
    const at = (t: number) => ({ l: 0.1, t, r: 0.5, b: t + 0.02 });
    vi.spyOn(api, "documentPageBoxes").mockImplementation(async (_url, _page, text) => ({ boxes: text === "32,494" ? [at(0.8)] : [at(0.1), at(0.8)] }));
    render(<PdfPageView rawUrl={RAW} page={2} pages={3} onPage={() => {}} zoom={100} onZoom={() => {}} mark="Statements of earnings Net sales 32,494" value="32,494" />);
    await within(viewer()).findAllByRole("img", { name: "Page 2" });
    const pane = viewer().querySelector<HTMLElement>(".pdf-view-page")!;
    Object.defineProperties(pane, { scrollHeight: { value: 1000 }, clientHeight: { value: 200 } });
    fireEvent.load(viewer().querySelector(".source-page-img")!);
    await waitFor(() => expect(pane.scrollTop).toBe(700));
  });

  it("says so when the text is not on the page image", async () => {
    vi.spyOn(api, "documentPageBoxes").mockResolvedValue({ boxes: [] });
    render(<Held mark="nowhere" />);
    expect(await screen.findByText("The text could not be located on this page image.")).toBeTruthy();
  });
});
