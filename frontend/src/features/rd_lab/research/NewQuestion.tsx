import { useRef } from "react";
import { ScreenHead } from "../../../components/ScreenHead";
import { setLeaveGuard } from "../../../lib/leaveGuard";
import { createFolder, saveStep, startAgent, useFolderAction } from "./api";
import type { FolderView, Question } from "./contents";
import { QuestionForm } from "./QuestionForm";
import { folderHref } from "./words";

const TITLE = 90;
const titleOf = (question: string) => (question.length <= TITLE ? question : `${question.slice(0, TITLE).replace(/\s+\S*$/, "")}…`);

export function NewQuestion() {
  const made = useRef<FolderView | null>(null); // a second try after a refusal goes on with the same folder
  const start = useFolderAction("new", async (question: Question) => {
    made.current ??= await createFolder(titleOf(question.question));
    made.current = await saveStep(made.current, "question", question);
    return startAgent(made.current.folder_id);
  }, (folder) => { setLeaveGuard(null); window.location.hash = folderHref(folder.folder_id); });
  return (
    <div className="tb-page">
      <ScreenHead title="New question" above={[{ label: "Research", href: "#/research" }]} />
      <p className="tb-intro">The agent searches studies, takes the companies&apos; figures from their SEC filings and works out what the effect does to their cash flows and value. It stops three times for your approval.</p>
      <QuestionForm save="Start research" busy={start.isPending} error={start.error} onSave={start.mutate} onCancel={() => { window.location.hash = "#/research"; }} />
    </div>
  );
}
