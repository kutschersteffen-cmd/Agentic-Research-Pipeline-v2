import { useLocation } from "react-router-dom";
import { PageIcon } from "../../../components/Icon";
import { useFolder, useFolders } from "./api";
import { STEPS, currentStep, folderHref, isStep, needYou, stepDot } from "./words";

/** The Research part of Theme Lab's left pane: the link with how many questions wait for a person, and the steps of the open question. */
export function ResearchNav() {
  const [, tab, id, step] = useLocation().pathname.split("/").map(decodeURIComponent);
  const open = tab === "research" && id && id !== "new" ? id : null;
  const folders = useFolders();
  const folder = useFolder(open).data;
  const waiting = needYou(Array.isArray(folders.data) ? folders.data : []);
  const shown = folder && (isStep(step) ? step : currentStep(folder));
  return (
    <>
      <a href="#/research" aria-current={tab !== "research" ? undefined : open ? true : "page"}>
        <PageIcon page="Research" />Research
        {waiting > 0 && <><span className="tb-waiting" aria-hidden="true">{waiting}</span><span className="visually-hidden">, {waiting} need you</span></>}
      </a>
      {folder && (
        <>
          <h3 className="rs-nav-title" title={folder.title}>{folder.title}</h3>
          {STEPS.map(([id_, name], i) => {
            const [dot, says] = stepDot(folder, id_);
            return (
              <a key={id_} href={folderHref(folder.folder_id, id_)} aria-current={id_ === shown ? "page" : undefined}>
                <span className="tb-dot" data-state={dot} aria-hidden="true" />{name}
                <span className="visually-hidden">, {says}</span>
                <span className="rs-nav-number" aria-hidden="true">{i + 1}</span>
              </a>
            );
          })}
        </>
      )}
    </>
  );
}
