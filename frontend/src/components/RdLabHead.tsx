import type { ReactNode } from "react";
import { WorkspaceDrawing } from "./WorkspaceDrawing";
import { ScreenHead } from "./ScreenHead";

/** The head of an inner R&D Lab page in the Linear look: breadcrumb `Theme Lab / <title>`, the workspace drawing (not lit)
 * left of the title, the purpose line under it and an optional actions slot on the right. The page root carries
 * `page scr-page`, which scopes the look (styles/screenLinear.css). */
export function RdLabHead({ title, purpose, actions, workspace = ["Theme Lab", "#/rdLab"] }: { title: string; purpose: string; actions?: ReactNode; workspace?: [label: string, href: string] }) {
  return (
    <ScreenHead
      workspace={workspace}
      crumbs={[[title]]}
      title={title}
      lead={purpose}
      aside={actions}
      icon={<span className="scr-drawing" data-workspace-drawing="rdLab"><WorkspaceDrawing id="rdLab" accent={null} known fit /></span>}
    />
  );
}
