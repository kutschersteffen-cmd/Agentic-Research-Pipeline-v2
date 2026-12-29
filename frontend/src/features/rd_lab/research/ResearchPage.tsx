import "../../../styles/themeBuilder.css";
import "./research.css";
import { FolderPage } from "./FolderPage";
import { NewQuestion } from "./NewQuestion";
import { ResearchList } from "./ResearchList";
import { isStep } from "./words";

/** Research: questions that an agent works on in seven steps (spec research-folder). `#/research`, `#/research/new`, `#/research/<folder>/<step>`. */
export function ResearchPage({ params: [id, step] }: { params: string[] }) {
  if (!id) return <ResearchList />;
  if (id === "new") return <NewQuestion />;
  return <FolderPage key={id} folderId={id} step={isStep(step) || step === "watch" ? step : null} />;
}
