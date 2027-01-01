import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import { typedApi, unwrap } from "../../api/typedClient";
import { searchHref, type LookupAddress } from "./address";
import { nextHref } from "../theme-lab/tabs";
import { Failure, Loading, Note, StepPage } from "./parts";
import { refOf, useThemes } from "./themeApi";

/** A link that names a theme without its version, or a run of a theme: goes to the page the theme waits on, or to the run of the run's version. */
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
    const to = runId ? searchHref({ ...ref, version: params?.taxonomy_version ?? 1 }, "run") : nextHref(newest);
    return <Navigate to={to.slice(1)} replace />;
  }
  return (
    <StepPage title="Overview">
      <Failure of={error} />
      <Note action={<a className="button-link" href="#/rdLab">Go to Overview</a>}>This link leads to a theme or a run that Theme Lab does not have.</Note>
    </StepPage>
  );
}
