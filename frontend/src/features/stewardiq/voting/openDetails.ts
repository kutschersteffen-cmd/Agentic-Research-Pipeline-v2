import { createContext, useContext } from "react";
import type { Line } from "./api";

/** What a click on a vote, a meeting or a reason opens in the right panel. */
export type Detail =
  | { kind: "vote"; line: Line }
  | { kind: "meeting"; id: string }
  | { kind: "reason"; guideline: string; meeting: string };

export const DetailsContext = createContext<(detail: Detail) => void>(() => {});
export const useDetails = () => useContext(DetailsContext);

/** The title of the right panel. */
export const headingOf = (detail: Detail) => (detail.kind === "vote" ? ["Item", detail.line.item_number].filter(Boolean).join(" ") : detail.kind === "meeting" ? "Meeting" : "Reason");
