// Spec nine-medium-ux-findings, slice 2: the typed search stands in the address as `q`.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Link, MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { useAddressListSearch, useListSearch } from "../src/lib/useListSearch";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const names = [...Array.from({ length: 10 }, (_, i) => `Company ${i}`), "Nucor Corp"];

function Where() {
  const { pathname, search } = useLocation();
  return <output aria-label="address">{pathname + search}</output>;
}
function Address({ rows = names }: { rows?: string[] }) {
  const { shown, search } = useAddressListSearch(rows, (r) => r, "Search companies");
  return <>{search}<ul>{shown.map((r) => <li key={r}>{r}</li>)}</ul><Where /></>;
}
function Plain() {
  const { shown, search } = useListSearch(names, (r) => r, "Search companies");
  return <>{search}<ul>{shown.map((r) => <li key={r}>{r}</li>)}</ul><Where /></>;
}
const field = () => screen.getByRole("searchbox", { name: "Search companies" }) as HTMLInputElement;
const address = () => screen.getByLabelText("address").textContent;
const type = (text: string) => fireEvent.change(field(), { target: { value: text } });
const wait = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

test("300 ms after the last key the trimmed text stands in the address, beside what is there (AC-14)", () => {
  render(<MemoryRouter initialEntries={["/companies?scope=all"]}><Address /></MemoryRouter>);
  type(" nucor ");
  wait(200);
  expect(address()).toBe("/companies?scope=all");
  wait(150);
  expect(address()).toBe("/companies?scope=all&q=nucor");
  expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Nucor Corp"]); // the rows do not wait
});

test("an address with q fills the field and the list (AC-15, AC-16)", () => {
  render(<MemoryRouter initialEntries={["/companies?q=nucor"]}><Address /></MemoryRouter>);
  expect(field().value).toBe("nucor");
  expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Nucor Corp"]);
  wait(1000);
  expect(address()).toBe("/companies?q=nucor");
});

test("the entry is replaced, not added: Back leaves the list (AC-18)", () => {
  function Back() {
    const go = useNavigate();
    return <button type="button" onClick={() => go(-1)}>Back</button>;
  }
  render(<MemoryRouter initialEntries={["/home", "/companies"]} initialIndex={1}><Address /><Back /></MemoryRouter>);
  for (const text of ["n", "nu", "nuc"]) { type(text); wait(100); }
  wait(400);
  expect(address()).toBe("/companies?q=nuc");
  fireEvent.click(screen.getByRole("button", { name: "Back" }));
  expect(address()).toBe("/home");
});

test("an empty field removes q", () => {
  render(<MemoryRouter initialEntries={["/companies?scope=all&q=nucor"]}><Address /></MemoryRouter>);
  type("");
  wait(400);
  expect(address()).toBe("/companies?scope=all");
});

test("a link without q opens the list with an empty field (AC-20)", () => {
  render(<MemoryRouter initialEntries={["/companies?q=nucor"]}><Address /><Link to="/companies">Companies</Link></MemoryRouter>);
  expect(field().value).toBe("nucor");
  fireEvent.click(screen.getByRole("link", { name: "Companies" }));
  expect(field().value).toBe("");
  expect(screen.getAllByRole("listitem")).toHaveLength(11);
  wait(1000);
  expect(address()).toBe("/companies");
});

test("the field keeps its focus while the address is written (AC-21)", () => {
  render(<MemoryRouter initialEntries={["/companies"]}><Address /></MemoryRouter>);
  field().focus();
  type("nucor");
  wait(400);
  expect(address()).toBe("/companies?q=nucor");
  expect(document.activeElement).toBe(field());
});

test("a list too short for the field ignores q", () => {
  render(<MemoryRouter initialEntries={["/companies?q=nucor"]}><Address rows={names.slice(0, 4)} /></MemoryRouter>);
  expect(screen.queryByRole("searchbox")).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(4);
  wait(1000);
  expect(address()).toBe("/companies?q=nucor");
});

test("another list that uses useListSearch does not touch the address (AC-23)", () => {
  render(<MemoryRouter initialEntries={["/companies?q=other"]}><Plain /></MemoryRouter>);
  expect(field().value).toBe("");
  type("nucor");
  wait(1000);
  expect(address()).toBe("/companies?q=other");
});

test("without a router the search works and there is no address", () => {
  function Alone() {
    const { shown, search } = useAddressListSearch(names, (r) => r, "Search companies");
    return <>{search}<ul>{shown.map((r) => <li key={r}>{r}</li>)}</ul></>;
  }
  render(<Alone />);
  type("nucor");
  wait(400);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
});
