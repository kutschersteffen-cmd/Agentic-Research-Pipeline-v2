import "./ui.css";
import type { ThHTMLAttributes } from "react";
import { Icon } from "../Icon";

export type Sorted = "ascending" | "descending" | "none";
const ICON = { ascending: "Sorted up", descending: "Sorted down", none: "Sort" } as const;

/** What `sorted` is for a column: `on` says whether the table is sorted by it. */
export const sortedAs = (on: boolean, desc: boolean | undefined): Sorted => (!on ? "none" : desc ? "descending" : "ascending");

/** The head of a column that sorts the table. */
export function SortHead({ name, sorted, onSort, ...th }: { name: string; sorted: Sorted; onSort: () => void } & ThHTMLAttributes<HTMLTableCellElement>) {
  return <th {...th} scope="col" aria-sort={sorted}><button type="button" className="ui-sort" onClick={onSort}>{name}<Icon name={ICON[sorted]} /></button></th>;
}
