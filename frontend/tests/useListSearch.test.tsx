import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { useListSearch } from "../src/lib/useListSearch";

afterEach(cleanup);

function List({ rows }: { rows: string[] }) {
  const { shown, search } = useListSearch(rows, (r) => r, "Search companies");
  return <>{search}<ul>{shown.map((r) => <li key={r}>{r}</li>)}</ul></>;
}
const names = [...Array.from({ length: 10 }, (_, i) => `Company ${i}`), "RWE AG Germany"];

test("a list of up to 10 rows has no search field", () => {
  render(<List rows={names.slice(0, 10)} />);
  expect(screen.queryByRole("searchbox")).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(10);
});

test("a longer list shows the rows that have every word typed, in any order and case", () => {
  render(<List rows={names} />);
  expect(screen.getAllByRole("listitem")).toHaveLength(11);
  fireEvent.change(screen.getByRole("searchbox", { name: "Search companies" }), { target: { value: "germany rwe" } });
  expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["RWE AG Germany"]);
  expect(screen.getByRole("status").textContent).toBe("1 of 11");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "xyz" } });
  expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  expect(screen.getByRole("status").textContent).toBe("Nothing matches.");
});
