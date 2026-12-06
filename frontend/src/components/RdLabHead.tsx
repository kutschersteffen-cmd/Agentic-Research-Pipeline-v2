import type { ReactNode } from "react";
import { WorkspaceDrawing } from "./WorkspaceDrawing";
import { PinnedAsk } from "./PinnedAsk";

/** The head of an R&D Lab page, as Argus Start's: the workspace drawing (not lit) left of the title, the purpose line
 * under it and an optional actions slot on the right. */
export function RdLabHead({ title, purpose, actions }: { title: string; purpose: string; actions?: ReactNode }) {
  return (
    <div className="ws-head">
      <div className="argus-head">
        <span className="argus-head-icon" data-workspace-drawing="rdLab">
          <WorkspaceDrawing id="rdLab" accent={null} known fit />
        </span>
        <h1>{title}</h1>
        {actions && <span className="argus-head-actions">{actions}</span>}
      </div>
      <p className="help-text">{purpose}</p>
    </div>
  );
}

/** A page's content on the left with Ask ARP pinned on the right (Argus Start's layout); below the content on a phone. */
export function WithAsk({ about, canAsk, suggestions, children }: { about: string; canAsk: boolean; suggestions: string[]; children: ReactNode }) {
  return (
    <div className="argus-layout">
      <div>{children}</div>
      <PinnedAsk about={about} canAsk={canAsk} suggestions={suggestions} context={{ workspace: "rd_lab" }} />
    </div>
  );
}
