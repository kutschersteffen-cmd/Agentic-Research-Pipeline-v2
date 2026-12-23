import { createContext, useContext } from "react";
import type { Line } from "./api";
import type { Filters } from "./filters";
import type { Page } from "./layouts";

/** What a click on a vote, a meeting or a reason opens in the right panel. */
export type Detail =
  | { kind: "vote"; line: Line }
  | { kind: "meeting"; id: string }
  | { kind: "reason"; guideline: string; meeting: string };

export const DetailsContext = createContext<(detail: Detail) => void>(() => {});
export const useDetails = () => useContext(DetailsContext);

/** Goes to a page with these filters. */
export type OpenPage = (page: Page, filters: Filters) => void;
export const OpenPageContext = createContext<OpenPage>(() => {});
export const useOpenPage = () => useContext(OpenPageContext);

/** The title of the right panel. */
export const headingOf = (detail: Detail) => (detail.kind === "vote" ? ["Item", detail.line.item_number].filter(Boolean).join(" ") : detail.kind === "meeting" ? "Meeting" : "Reason");

/** Whether a widget is drawn for a file: then it lists more and one table names every meeting. */
export const InFileContext = createContext(false);
export const useInFile = () => useContext(InFileContext);
