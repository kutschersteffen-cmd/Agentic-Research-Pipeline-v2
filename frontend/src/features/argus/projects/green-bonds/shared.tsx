import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { errorDetail } from "../../../../lib/barrier";
import { dayMonth } from "../../../../lib/issuer360";
import { projectHref } from "../../../../lib/argusProjects";
import type { Project } from "../../../../types";
import { usePhone } from "../Missing";
import { useCanEdit } from "../useCanEdit";
import { percent, statusOf, type Followed, type Use } from "./figures";
import { SchemaModal } from "../../../transition/workbench/SchemaModal";
import { PRESET, usePresetState } from "./useGreenBonds";
import { Icon } from "../../../../components/Icon";

export const bondHref = (project: Project, securityId: string) => `${projectHref(project.project_id, "results")}?bond=${encodeURIComponent(securityId)}`;

export function BondName({ project, row: { bond } }: { project: Project; row: Followed }) {
  return (
    <span className="gbo-name">
      <a href={bondHref(project, bond.security_id)}>{bond.name}</a>
      {bond.issuer && bond.issuer !== bond.name && <small className="muted">{bond.issuer}</small>}
    </span>
  );
}

export function Status({ project, row }: { project: Project; row: Followed }) {
  const { text, need } = statusOf(row);
  if (row.open > 0 && !row.bond.report_overdue) return <a data-need href={projectHref(project.project_id, "review")}>{text}</a>;
  return <span data-need={need || undefined}>{text}</span>;
}

/** The allocated proceeds of one report as one bar; what the uses leave open stays empty. */
export function UseBar({ uses }: { uses: Use[] }) {
  const total = Math.max(1, uses.reduce((sum, u) => sum + u.share, 0));
  return <span className="gbo-bar" aria-hidden="true">{uses.map((u) => <i key={u.id} data-use={u.id} style={{ width: `${(100 * u.share) / total}%` }} />)}</span>;
}

/** The parts of a bar in words, each with its colour. */
export function UseWords({ uses }: { uses: Use[] }) {
  return <span className="gbo-words">{uses.map((u) => <span key={u.id}><i data-use={u.id} aria-hidden="true" />{u.label} <span className="mono">{percent(u.share)}</span></span>)}</span>;
}

/** What the project lacks before it can show the use of proceeds: the preset's release, then the project's own copy of it. `link`: off where the page already links to Setup. */
export function SchemaNeeded({ project, link = true }: { project: Project; link?: boolean }) {
  const queryClient = useQueryClient();
  const canEdit = useCanEdit();
  const phone = usePhone();
  const preset = usePresetState();
  const [open, setOpen] = useState(false);
  const install = useMutation({
    mutationFn: () => api.installPreset(PRESET),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["schema-overview"] }); setOpen(true); },
  });
  return (
    <div className="gbo-needed">
      <p>Copy the schema Green bond report to see the use of proceeds. {link && !phone && preset?.released && canEdit && <a href={projectHref(project.project_id, "setup")}>Open Setup</a>}</p>
      {preset && !preset.released && (
        <p>
          <span className="aprj-need">The schema Green bond report is not released yet.</span>{" "}
          {preset.saved && <button type="button" className="link-button" onClick={() => setOpen(true)}>Open this schema</button>}
          {!preset.saved && canEdit && <> <button type="button" className="btn-ghost" disabled={install.isPending} aria-busy={install.isPending} onClick={() => install.mutate()}><Icon name="Add" />Add it as a draft</button></>}
        </p>
      )}
      {open && <SchemaModal schemaId={PRESET} onClose={() => setOpen(false)} />}
      {install.isError && <p className="error-text" role="alert">{errorDetail(install.error)}</p>}
    </div>
  );
}

/** The bonds whose report is overdue, each with the way to its page. */
export function MissingReports({ project, rows }: { project: Project; rows: Followed[] }) {
  return rows.filter((r) => r.bond.report_overdue).map((r) => (
    <tr key={r.bond.security_id}>
      <td><strong>{r.bond.name}: report missing</strong><small className="muted gbo-under">Due since {dayMonth(r.bond.report_due)}</small></td>
      <td><a href={bondHref(project, r.bond.security_id)} aria-label={`Open ${r.bond.name}`}>Open</a></td>
    </tr>
  ));
}
