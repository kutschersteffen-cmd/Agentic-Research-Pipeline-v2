import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import { typedApi, unwrap } from "../../api/typedClient";
import { stepHref, type LookupAddress } from "./address";
import { Failure, Loading, Note, StepPage } from "./parts";
import { nextStepOf, refOf, useThemes } from "./themeApi";

/** A link that names a theme without its version, or a run of a theme: goes to the theme's next step, or to the companies of the run's version. */
export function FindTheme({ address }: { address: LookupAddress }) {
  const runId = "run" in address ? address.run : null;
  const themes = useThemes();
  const run = useQuery({
    queryKey: ["theme-builder", "run-manifest", runId],
    enabled: runId !== null,
    queryFn: async () => unwrap(await typedApi.GET("/api/runs/{run_id}", { params: { path: { run_id: runId! } } })),
  });
  const error = themes.error ?? run.error;
  if (!error && (!themes.isFetchedAfterMount || // the list of an earlier page may miss a new theme or a newer version
    !themes.data || (runId && !run.data))) return <Loading />;
  const params = run.data?.params as { taxonomy_id?: string; taxonomy_version?: number | null } | undefined;
  const id = "run" in address ? params?.taxonomy_id : address.theme;
  const newest = themes.data?.filter((t) => t.taxonomy_id === id).at(-1);
  if (newest) {
    const ref = refOf(newest);
    const to = runId ? stepHref("companies", { ...ref, version: params?.taxonomy_version ?? 1 }) : stepHref(nextStepOf(newest), ref);
    return <Navigate to={to.slice(1)} replace />;
  }
  return (
    <StepPage title="Themes & Radar">
      <Failure of={error} />
      <Note action={<a className="button-link" href="#/rdLab">Go to Themes &amp; Radar</a>}>This link leads to a theme or a run that Theme Lab does not have.</Note>
    </StepPage>
  );
}
