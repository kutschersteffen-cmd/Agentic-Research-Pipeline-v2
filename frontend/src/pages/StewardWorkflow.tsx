import { lazy, useState, useEffect } from "react";
import { api } from "../api/client";
import { StewardHead } from "../components/StewardHead";
import { useMe } from "../lib/reviewer";
import { STAGE_TABS } from "./steward/common";
import { DraftingStudio } from "./steward/drafting";
import { WorkbenchStudio } from "./steward/workbench";
import { StewardReporting } from "../features/stewardiq/reporting/StewardReporting";

export { STAGE_TABS };

const ClientOverlay = lazy(() => import("../features/stewardiq/ClientOverlay").then((x) => ({ default: x.ClientOverlay })));

/** Which companies the house program covers (see backend stewardship/universe.py): the buttons go in the head, the count and hint under it. */
function useHouseUniverse(onChanged: () => void) {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof api.getHouseUniverse>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reviewer = useMe()?.name ?? "";
  useEffect(() => {
    api.getHouseUniverse().then(setInfo, (e: Error) => setError(e.message));
  }, []);
  async function choose(source: "sample" | "portfolio") {
    setError(null);
    try {
      await api.setHouseUniverse({ source });
      setInfo(await api.getHouseUniverse());
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const buttons = info && (
    <div className="toolbar">
      <span className="muted">Companies covered:</span>
      {(["sample", "portfolio"] as const).map((s) => (
        <button
          key={s}
          className={info.source === s ? "nav-tab active" : "nav-tab"}
          aria-pressed={info.source === s}
          disabled={!reviewer.trim() && info.source !== s}
          onClick={() => info.source !== s && choose(s)}
        >
          {s === "sample" ? "Synthetic sample" : "Portfolio holdings"}
        </button>
      ))}
    </div>
  );
  const note = (
    <>
      {info && (
        <p className="muted">
          {info.issuers} companies{info.set_by ? ` · set by ${info.set_by}` : ""}
          {!reviewer.trim() && " · enter your name at the bottom of the sidebar to change it"}
        </p>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </>
  );
  return { buttons, note };
}

/** The page's title is the screen's name from the StewardIQ menu, not the workspace's. */
const TITLES = { workbench: "Priority worklist", drafting: "Drafting", mandates: "Client overlay", reporting: "Reporting" } as const;

/** StewardIQ workspace: Selection Workbench, Outreach Drafting, Client overlay and FIR VOICE Reporting. */
export function StewardWorkflow({ initialTab, mandateId }: { initialTab?: string; mandateId?: string }) {
  const tab = initialTab === "drafting" || initialTab === "mandates" || initialTab === "reporting" ? initialTab : "workbench";
  const [reloadKey, setReloadKey] = useState(0);
  const bump = () => setReloadKey((k) => k + 1);
  const universe = useHouseUniverse(bump);

  return (
    <div className="steward-page page scr-page scr-flat">
      <StewardHead
        title={TITLES[tab]}
        lead="Prioritise companies for engagement, manage programmes and notes, and review outreach drafts with four-eyes approval."
        aside={universe.buttons}
      />
      {universe.note}
      {tab === "workbench" && <WorkbenchStudio key={reloadKey} />}
      {tab === "drafting" && <DraftingStudio key={reloadKey} />}
      {tab === "mandates" && <ClientOverlay key={reloadKey} mandateId={mandateId} />}
      {tab === "reporting" && <StewardReporting />}
    </div>
  );
}
