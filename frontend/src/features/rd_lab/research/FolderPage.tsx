import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { Select } from "../../../components/ui/Select";
import { isNotFound } from "../../../lib/apiError";
import { Loading, useRights } from "../../../pages/theme-builder/parts";
import { useFolder } from "./api";
import { AssumptionsStep } from "./AssumptionsStep";
import { CalculationStep } from "./CalculationStep";
import { CheckStep } from "./CheckStep";
import { contentOf, stepOf, type FolderView, type Shown, type Step } from "./contents";
import { FindingsStep } from "./FindingsStep";
import { FolderNote } from "./FolderNote";
import { QuestionStep } from "./QuestionStep";
import { ReportStep } from "./ReportStep";
import { SourcesStep } from "./SourcesStep";
import { STEPS, currentStep, folderHref, stepDot, stepName, watchDot } from "./words";
import { WatchStep } from "./WatchStep";

const ABOVE = [{ label: "Research", href: "#/research" }];

/** One question with its seven steps. Without a step in the address the page follows the agent. */
export function FolderPage({ folderId, step }: { folderId: string; step: Shown | null }) {
  const { data: folder, isError, error } = useFolder(folderId);
  if (!folder) return (
    <div className="tb-page">
      <ScreenHead title="Research" />
      {!isError ? <Loading /> : isNotFound(error) ? <p>This question does not exist. <a href="#/research">Back to Research</a></p> : <LoadError what="The question" error={error} />}
    </div>
  );
  const shown = step ?? currentStep(folder);
  return (
    <div className="tb-page">
      <ScreenHead title={folder.title} above={ABOVE} />
      <div className="rs-step-pick">
        <Select name="Step" value={shown} onChange={(to) => { window.location.hash = folderHref(folder.folder_id, to); }}
          options={[...STEPS.map(([id, name], i) => ({ value: id as Shown, label: `${i + 1}. ${name} (${stepDot(folder, id)[1]})` })), { value: "watch" as Shown, label: `8. Watch (${watchDot(folder)[1]})` }]} />
      </div>
      {shown === "watch" ? <WatchStep folder={folder} /> : <OpenStep key={`${shown}/${stepOf(folder, shown).record?.version ?? 0}`} folder={folder} step={shown} />}
    </div>
  );
}

/** What a step's own component gets. `canEdit`: the person may change it now. */
export type StepProps = { folder: FolderView; canEdit: boolean };

function OpenStep({ folder, step }: { folder: FolderView; step: Step }) {
  const rights = useRights();
  const [unsaved, setUnsaved] = useState(false);
  const { state } = stepOf(folder, step);
  const before = folder.steps.slice(0, STEPS.findIndex(([id]) => id === step));
  const canEdit = rights.canEdit && folder.run?.state !== "running" && before.every((s) => s.state === "done");
  const props = { folder, canEdit };
  return (
    <>
      <FolderNote folder={folder} shown={step} unsaved={unsaved} />
      <div className="tb-section-head rs-step-head">
        <h2>{stepName(step)}</h2>
        {state === "outdated" && <p className="muted"><Icon name="Outdated" />Outdated: an earlier step changed. The agent writes this step again.</p>}
      </div>
      {step === "question" ? <QuestionStep {...props} />
        : step === "sources" ? <SourcesStep {...props} />
        : !contentOf(folder, step) ? <p className="muted">Nothing here yet.{folder.next_step !== step && " This step starts when the steps before it are done."}</p>
        : step === "findings" ? <FindingsStep folder={folder} />
        : step === "assumptions" ? <AssumptionsStep {...props} onUnsaved={setUnsaved} />
        : step === "calculation" ? <CalculationStep folder={folder} />
        : step === "check" ? <CheckStep folder={folder} />
        : <ReportStep folder={folder} />}
    </>
  );
}
