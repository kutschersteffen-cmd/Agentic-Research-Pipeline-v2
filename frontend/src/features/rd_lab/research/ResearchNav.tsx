import { useLocation } from "react-router-dom";
import { PaneGroup, PaneRow } from "../../../components/workbench/PaneRows";
import { useFolder, useFolders } from "./api";
import { STEPS, currentStep, folderHref, folderState, isStep, needYou, stepDot, watchDot } from "./words";

function useOpenFolder() {
  const [, tab, id, step] = useLocation().pathname.split("/").map(decodeURIComponent);
  return { here: tab === "research", open: tab === "research" && id && id !== "new" ? id : null, step };
}

/** Research in Theme Lab's left pane, with how many questions wait for a person. */
export function ResearchNav() {
  const { here, open } = useOpenFolder();
  const { data } = useFolders();
  const folders = Array.isArray(data) ? data : [];
  const waiting = needYou(folders);
  const running = folders.filter((f) => folderState(f).tone === "run").length;
  return <PaneRow name="Research" to="#/research" current={here && (open ? "true" : "page")} count={waiting || null} state={{ waiting, running }} />;
}

/** The steps of the open question, as the level under Research. A step the work has not reached has no link. */
export function ResearchSteps() {
  const { open, step } = useOpenFolder();
  const folder = useFolder(open).data;
  if (!folder) return null;
  const shown = isStep(step) || step === "watch" ? step : currentStep(folder);
  return (
    <PaneGroup title={folder.title} sub>
      {[...STEPS, ["watch", "Watch"] as const].map(([id, name]) => {
        const [dot, says] = id === "watch" ? watchDot(folder) : stepDot(folder, id);
        const reached = says !== "not started" || id === shown || id === folder.next_step;
        return <PaneRow key={id} name={name} to={reached ? folderHref(folder.folder_id, id) : null} icon={false} count={dot === "warn" || dot === "fail" ? 1 : null} current={id === shown && "page"} />;
      })}
    </PaneGroup>
  );
}
