import "../styles/argusScreens.css";
import "../styles/stewardMeridian.css";
import { useState, useEffect } from "react";
import { api } from "../api/client";
import { ScreenHead as ArgusScreenHead } from "../components/argus/ScreenHead";
import { apiMessage } from "../lib/apiError";
import { useMe } from "../lib/reviewer";
import { STAGE_TABS } from "./steward/common";
import { DraftingStudio } from "./steward/drafting";
import { StewardReporting } from "../features/stewardiq/reporting/StewardReporting";
import { StewardReviewQueue } from "../features/stewardiq/review/StewardReviewQueue";

export { STAGE_TABS };

/** Which companies the house program covers (see backend stewardship/universe.py): the buttons go in the head, the count and hint under it. */
function useHouseUniverse(onChanged: () => void) {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof api.getHouseUniverse>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reviewer = useMe()?.name ?? "";
  useEffect(() => {
    api.getHouseUniverse().then(setInfo, (e: unknown) => setError(apiMessage(e)));
  }, []);
  async function choose(source: "sample" | "portfolio") {
    setError(null);
    try {
      await api.setHouseUniverse({ source });
      setInfo(await api.getHouseUniverse());
      onChanged();
    } catch (e) {
      setError(apiMessage(e));
    }
  }
  const buttons = info && (
    <div className="st-seg" role="group" aria-label="Companies covered" style={{ margin: 0 }}>
      {(["sample", "portfolio"] as const).map((s) => (
        <button
          key={s}
          type="button"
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
          {!reviewer.trim() && " · enter your name under Account on the left rail to change it"}
        </p>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </>
  );
  return { buttons, note };
}

/** The page's title is the screen's name from the StewardIQ menu, not the workspace's. */
const TITLES = { drafting: "Drafting", reporting: "Reporting" } as const;

/** StewardIQ workspace: Outreach Drafting, FIR VOICE Reporting and the Review Queue. */
export function StewardWorkflow({ initialTab }: { initialTab?: string }) {
  const tab = initialTab === "reporting" || initialTab === "review" ? initialTab : "drafting";
  const [reloadKey, setReloadKey] = useState(0);
  const bump = () => setReloadKey((k) => k + 1);
  const universe = useHouseUniverse(bump);
  if (tab === "review") return <StewardReviewQueue />; // its own head, none of this page's

  return (
    <section className="steward-page page scr scr-page scr-flat st-meridian">
      <ArgusScreenHead title={TITLES[tab]}>
        {universe.buttons}
      </ArgusScreenHead>
      {universe.note}
      {tab === "drafting" && <DraftingStudio key={reloadKey} />}
      {tab === "reporting" && <StewardReporting />}
    </section>
  );
}
