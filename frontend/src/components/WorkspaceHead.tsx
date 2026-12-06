import type { ReactNode } from "react";
import { WORKSPACES, type WorkspaceId } from "../lib/processes";
import type { Accent } from "../lib/workspaceDrawing";
import { WorkspaceDrawing } from "./WorkspaceDrawing";

/** The head of a workspace's page: breadcrumb, a status pill, its drawing beside the name and purpose, then the buttons (`children`). */
export function WorkspaceHead({ id, pill, accent = null, known = true, children }: { id: WorkspaceId; pill?: ReactNode; accent?: Accent | null; known?: boolean; children?: ReactNode }) {
  const w = WORKSPACES.find((x) => x.id === id)!;
  return (
    <header className="ws-head">
      <p className="ws-head-crumb">
        {w.short ?? w.name} <span>/</span> <span>Overview</span>
      </p>
      {pill && (
        <p className="ws-head-pill">
          <i aria-hidden="true" />
          {pill}
        </p>
      )}
      <div className="ws-head-main">
        <div className="ws-head-drawing">
          <WorkspaceDrawing id={id} accent={accent} known={known} fit />
        </div>
        <div>
          <h1>{w.name}</h1>
          <p className="ws-head-purpose">{w.purpose}</p>
        </div>
      </div>
      {children && <div className="ws-head-actions">{children}</div>}
    </header>
  );
}
