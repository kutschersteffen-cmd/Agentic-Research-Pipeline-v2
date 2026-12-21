import { PanelHost, PanelPortal } from "./PanelHost";
import { useContextSelection, useShowPanel, type PanelSelection } from "../lib/contextPanel";
import type { Scoring } from "../lib/frameworks";
import { TryOnCompany } from "../pages/transition/TryOnCompany";

// One selection for every page that has it, so publishing never repeats (see PanelHost).
const SELECTION: PanelSelection = {
  title: "Try the framework",
  tabs: {},
  panes: [{ id: "ds-whatif", label: "What-If", content: <PanelHost id="ds-whatif" /> }],
};

/** The What-If preview of a framework's scoring (spec workbench-shell 3.6): a tab of the right pane, not a block of the page. The page
 * keeps the preview's state and draws it into the tab; the button opens the pane. */
export function WhatIfPane({ frameworkId, scoring }: { frameworkId: string; scoring: Scoring }) {
  useContextSelection(SELECTION);
  const show = useShowPanel();
  return (
    <>
      <p className="help-text">
        Try the scoring on a company in the What-If tab.
      </p>
      <p><button type="button" className="secondary" onClick={show}>Open What-If</button></p>
      <PanelPortal id="ds-whatif"><TryOnCompany frameworkId={frameworkId} scoring={scoring} /></PanelPortal>
    </>
  );
}
