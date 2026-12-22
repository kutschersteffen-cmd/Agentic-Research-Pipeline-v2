import { checkHref, flowHref, reviewHref } from "../../lib/argusFlow";

/** The extraction the settings profiles were opened from (`#/argus/settings?flow=<id>`): it stays the active study there. */
export const settingsFlow = (parts: string[], search: string): string | null =>
  parts[0] === "argus" && parts[1] === "settings" ? new URLSearchParams(search).get("flow") : null;

export interface StudyPage {
  label: string;
  /** Null while the study has not reached the page. */
  href: string | null;
}

export const SETUP_PAGES = ["Companies and documents", "Profile", "Check"] as const;

/** The pages of one Argus study in the order of the work: its extraction's three setup steps, then what its run shows. */
export function studyPages(flowId: string | null, runId: string | null): StudyPage[] {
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
