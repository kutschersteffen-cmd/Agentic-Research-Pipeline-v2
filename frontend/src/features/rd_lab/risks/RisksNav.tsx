import { useLocation } from "react-router-dom";
import { PaneGroup, PaneRow } from "../../../components/workbench/PaneRows";
import { candidateOpen, useWork, works, type Work } from "./api";
import { HOME } from "./parts";

const PAGES = [["", "Collection"], ["all", "All risks"], ["similar", "Similar risks"], ["sectors", "By sector"], ["companies", "By company"]] as const;
const PAGE_OF: Record<string, string> = { risk: "all", company: "companies" };

/** What waits for a person: the candidate for a new category, and theses nobody decided on. */
export const waitingIn = (work: Work | undefined) =>
  work?.collection ? (candidateOpen(work) ? 1 : 0) + Object.values(work.open_theses).reduce((a, b) => a + b, 0) : 0;

/** The Company risks part of Theme Lab's left pane. */
export function RisksNav() {
  const [, root, screen = ""] = useLocation().pathname.split("/");
  const work = useWork().data;
  const open = root === "risks" ? PAGE_OF[screen] ?? screen : null;
  const waiting = waitingIn(work);
  return (
    <PaneGroup title="Company risks">
      {PAGES.map(([page, name]) => (
        <PaneRow
          key={page} name={name} to={page ? `${HOME}/${page}` : HOME} current={open === page && (screen === page ? "page" : "true")}
          count={page === "all" ? waiting || null : null}
          state={{ waiting: page === "all" ? waiting : 0, running: page === "" && works(work) ? 1 : 0 }}
        />
      ))}
    </PaneGroup>
  );
}
