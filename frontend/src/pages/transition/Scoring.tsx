import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ScreenHead } from "../../components/ScreenHead";
import { useFrameworkChoice } from "../../lib/frameworkAssess";
import { fieldsOf, frameworksApi } from "../../lib/frameworks";
import { useMe } from "../../lib/reviewer";
import { FrameworkSwitch } from "./FrameworkSwitch";
import { ScoringStep } from "./frameworks/ScoringStep";
import { WhatIfPane } from "../../components/DsWhatIfPane";
import { frameworkPath } from "../../lib/frameworkSteps";

/** Screen 5 (`#/transition/scorecard?fw=<framework_id>`): the live version's components, rules and grades of the chosen
 * framework, read-only, and a try-out on one of its companies. The old `?tab=builder` address shows the same screen. */
export function ScoringScreen() {
  const { frameworks, chosen, select } = useFrameworkChoice();
  const me = useMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const liveVersion = frameworks.find((f) => f.framework_id === chosen)?.live_version ?? null;
  const live = useQuery({
    queryKey: ["framework-live", chosen, liveVersion],
    queryFn: () => frameworksApi.get(chosen, liveVersion!),
    enabled: liveVersion != null,
  });
  const editAsNewVersion = async () => {
    try {
      await frameworksApi.newVersion(chosen);
      await qc.invalidateQueries({ queryKey: ["frameworks"] });
      navigate(`/transition/frameworks/${chosen}`);
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle crumbs={[["Scoring"]]} title="Scoring" lead="How a framework turns its credibility and feasibility into a score and a grade: weighted components, ordered rules, grades." />
      <FrameworkSwitch frameworks={frameworks} chosen={chosen} onSelect={select} />
      {live.error && <p className="error-text" role="alert">{live.error.message}</p>}
      {live.isPending && liveVersion != null && <p className="muted" role="status">Loading…</p>}
      {live.data && (
        <>
          <p>
            Version {live.data.version}, live.{" "}
            <a href={`#${frameworkPath(chosen, 3)}`}>Components, rules and rating scale (framework step 4)</a>
            {me && me.role !== "viewer" && <> <button type="button" className="secondary" onClick={editAsNewVersion}>Edit as new version</button></>}
          </p>
          {error && <p className="error-text" role="alert">{error}</p>}
          <ScoringStep fields={fieldsOf(live.data)} set={() => undefined} locked projectId={live.data.project_id} />
          <WhatIfPane frameworkId={chosen} scoring={live.data.scoring} />
        </>
      )}
    </div>
  );
}
