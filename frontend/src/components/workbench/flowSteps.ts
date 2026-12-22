import { checkHref, flowHref, reviewHref } from "../../lib/argusFlow";

/** The extraction the settings profiles were opened from (`#/argus/settings?flow=<id>`): the left pane keeps its pages there. */
export const settingsFlow = (parts: string[], search: string): string | null =>
  parts[0] === "argus" && parts[1] === "settings" ? new URLSearchParams(search).get("flow") : null;

export interface ExtractionPage {
  label: string;
  /** Null while the extraction has not reached the page. */
  href: string | null;
}

export const SETUP_PAGES = ["Companies", "Extraction Profile", "Check"] as const;

/** The pages of one extraction in the order of the work: its three setup steps, then what its run shows. */
export function extractionPages(flowId: string | null, runId: string | null): ExtractionPage[] {
  const setup = flowId ? [flowHref(flowId, 1), flowHref(flowId, 3), checkHref(flowId)] : [];
  const run = runId && encodeURIComponent(runId);
  return [
    ...SETUP_PAGES.map((label, i) => ({ label, href: setup[i] ?? null })),
    { label: "Progress", href: run && `#/argus/glasbox/${run}` },
    { label: "Review", href: runId && reviewHref(runId) },
    { label: "Results", href: run && `#/argus/run/${run}` },
    { label: "Inspector", href: run && `#/argus/inspector/${run}` },
  ];
}
