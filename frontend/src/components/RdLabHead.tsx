import type { ReactNode } from "react";
import { WorkspaceDrawing } from "./WorkspaceDrawing";
import { ScreenHead, type Crumb } from "./ScreenHead";

/** The head of an inner R&D Lab page in the Linear look: breadcrumb `Theme Lab / <title>`, the workspace drawing (not lit)
 * left of the title, the purpose line under it and an optional actions slot on the right. The page root carries
 * `page scr-page`, which scopes the look (styles/screenLinear.css). `parents`: breadcrumbs between the workspace and the
 * title (a driver page: `Drivers`). */
export function RdLabHead({ title, purpose, actions, parents = [], workspace = ["Theme Lab", "#/rdLab"] }: { title: string; purpose: string; actions?: ReactNode; parents?: Crumb[]; workspace?: [label: string, href: string] }) {
  return (
    <ScreenHead
      workspace={workspace}
      crumbs={[...parents, [title]]}
      title={title}
      lead={purpose}
      aside={actions}
      icon={<span className="scr-drawing" data-workspace-drawing="rdLab"><WorkspaceDrawing id="rdLab" accent={null} known fit /></span>}
    />
  );
}
