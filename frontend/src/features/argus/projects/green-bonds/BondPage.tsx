import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { itemTabs } from "../../../../components/review/ItemPanel";
import { cellText } from "../../../../lib/argusLedger";
import { projectApi, projectHref, projectKeys, putProject } from "../../../../lib/argusProjects";
import { errorDetail } from "../../../../lib/barrier";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../../../lib/contextPanel";
import { dayMonth } from "../../../../lib/issuer360";
import type { Bond, Project } from "../../../../types";
import { Figure } from "../ProjectOverview";
import { StartRun } from "../StartRun";
import { useCanEdit } from "../useCanEdit";
import { heldText, percent, tonnesText, type Cell, type Followed, type Report } from "./figures";
import { SchemaNeeded, Status, UseBar } from "./shared";
import type { GreenBonds } from "./useGreenBonds";
import { Icon } from "../../../../components/Icon";
import { LoadError } from "../../../../components/LoadError";
import { lastError } from "../../../../lib/storing";

const KINDS = [["annual_report", "Annual report"], ["sustainability_report", "Sustainability report"]] as const;

type Kind = (typeof KINDS)[number][0];
/** The kinds the project's runs read; one kind stands for the annual report and the 10-K, and no choice in Setup means every kind. */
const readKinds = ({ document_kinds: chosen }: Project) =>
  KINDS.filter(([kind]) => chosen.length === 0 || chosen.includes(kind) || (kind === "annual_report" && chosen.includes("10-K")));

/** What a person can do about an overdue report. */
function ReportMissing({ project, bond }: { project: Project; bond: Bond }) {
  const queryClient = useQueryClient();
  const canEdit = useCanEdit();
  const kinds = readKinds(project);
  const [kind, setKind] = useState<Kind | undefined>(kinds[0]?.[0]);
  const refresh = () => queryClient.invalidateQueries({ queryKey: projectKeys.one(project.project_id) });
  const upload = useMutation({ mutationFn: (file: File) => projectApi.uploadDocument(project.project_id, bond.company_id!, kind!, file), onSuccess: refresh });
  const accept = useMutation({ mutationFn: () => projectApi.acceptWithoutReport(project.project_id, bond.security_id, bond.fiscal_year!), onSuccess: (next) => putProject(queryClient, next) });
  const error = lastError(upload, accept);
  if (!bond.report_overdue) return upload.isSuccess ? <div className="aprj-start"><span role="status">The report is in ARP. A run reads it.</span><StartRun project={project} /></div> : null;
  return (
    <section aria-labelledby="gbo-missing">
      <h2 id="gbo-missing" className="aprj-sub">Report missing</h2>
      <p><span className="aprj-need">Due since {dayMonth(bond.report_due)}.</span> Set in Setup: {project.setup.report_due_months} months after the issuer's year end.</p>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
      <table className="plain-table gbo-steps">
        <tbody>
          {canEdit && kind && (
            <tr>
              <td><strong>Upload the report</strong><small className="muted gbo-under">The next run reads it</small></td>
              <td>
                <div className="gbo-upload">
                  <select aria-label="Kind of report" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>{kinds.map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select>
                  <input type="file" aria-label="Upload the report" accept=".pdf,.html,.htm" disabled={upload.isPending} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) upload.mutate(file); }} />
                  {upload.isPending && <span className="muted loading" role="status">Uploading…</span>}
                </div>
              </td>
            </tr>
          )}
          <tr><td><strong>Ask the issuer</strong><small className="muted gbo-under">Engagements are kept in StewardIQ</small></td><td><a href="#/engagements">Open Engagements</a></td></tr>
          {canEdit && (
            <tr>
              <td><strong>Go on without a report for {bond.fiscal_year}</strong><small className="muted gbo-under">The bond stays marked as accepted without a report</small></td>
              <td><button type="button" className="btn-ghost" disabled={accept.isPending} aria-busy={accept.isPending} onClick={() => accept.mutate()}><Icon name="Approve" />Accept for this year</button></td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function UseOfProceeds({ report }: { report: Report }) {
  return (
    <section aria-labelledby="gbo-uses">
      <h2 id="gbo-uses" className="aprj-sub">Use of proceeds, {report.year}</h2>
      {report.uses.length === 0 && <p className="muted">No approved use of proceeds.</p>}
      <dl className="gbo-uses">
        {report.uses.map((u) => (
          <div key={u.id}>
            <dt>{u.label}</dt>
            <dd><UseBar uses={[u]} /><span className="mono">{percent(u.share)}</span><span className="muted"><span className="mono">{cellText(u.cell.value, u.cell.unit)}</span> {u.cell.unit}</span></dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

type Named = { name: string; cell: Cell };

/** Every approved value of the report; one that is picked shows its source in the right panel. */
function Values({ values, picked, onPick }: { values: Named[]; picked: string | undefined; onPick: (v: Named) => void }) {
  return (
    <section aria-labelledby="gbo-values">
      <h2 id="gbo-values" className="aprj-sub">Values of the report</h2>
      <div className="wb-scroll" role="group" aria-label="Values of the report" tabIndex={0}>
        <table className="plain-table">
          <thead><tr><th scope="col">Field</th><th scope="col">Value</th></tr></thead>
          <tbody>
            {values.map((v) => (
              <tr key={v.cell.field_id}>
                <td>{v.name}</td>
                <td className="aprj-cell gbo-value"><button type="button" className="aprj-cell-button" aria-pressed={picked === v.cell.field_id} aria-label={`Source of ${v.name}`} onClick={() => onPick(v)}><span className={typeof v.cell.value === "number" ? "mono" : undefined}>{cellText(v.cell.value, v.cell.unit)}</span>{v.cell.unit && typeof v.cell.value === "number" && <small> {v.cell.unit}</small>}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function useSourcePanel(row: Followed | undefined) {
  const [picked, setPicked] = useState<Named | null>(null);
  const show = useShowPanel();
  const cell = picked?.cell;
  const context = useQuery({ queryKey: ["review", "context", cell?.run_id, `${cell?.run_id}/${cell?.item_key}`], queryFn: () => api.getItemContext(cell!.run_id!, cell!.item_key!), enabled: !!cell?.run_id && !!cell.item_key });
  const issuer = row?.bond.issuer;
  const { data, error } = context;
  useContextSelection(useMemo<PanelSelection | null>(() => picked && {
    title: picked.name, detail: [issuer, picked.cell.year].filter(Boolean).join(", "),
    panes: error ? [{ id: "source", label: "Source", content: <LoadError what="The source" error={error} /> }] : undefined,
    tabs: data ? itemTabs(data.item, data, false, true) : {},
  }, [picked, issuer, data, error]));
  return { picked, pick: (v: Named) => { setPicked(v); show(); } };
}

/** One followed bond: what is held, what the report of its issuer says, and what to do when the report is missing. */
export function BondPage({ project, data: { rows, matrix, hasFields }, securityId }: { project: Project; data: GreenBonds; securityId: string }) {
  const row = rows.find((r) => r.bond.security_id === securityId);
  const { picked, pick } = useSourcePanel(row);
  const back = <a href={projectHref(project.project_id, "results")}>← All bonds</a>;
  if (!row) return <p className="aprj-back">{back} <span>The project does not follow this bond.</span></p>;
  const { bond, report } = row;
  const shared = bond.company_id !== null && rows.filter((r) => r.bond.company_id === bond.company_id).length > 1;
  const values = report && matrix ? matrix.fields.flatMap((f) => { const cell = f.source_field_id ? report.values[f.source_field_id] : undefined; return cell ? [{ name: f.name, cell }] : []; }) : [];
  return (
    <>
      <div className="aprj-back">{back} <strong>{bond.name}</strong> {bond.isin && <span className="mono muted">{bond.isin}</span>} <Status project={project} row={row} /></div>
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label="Held" value={heldText(bond.held_eur)} />
        <Figure label="Allocated" value={percent(report?.allocated ?? null)} />
        <Figure label="Avoided CO₂ per EUR 1 million" value={tonnesText(report?.avoidedPerMillion ?? null)} />
      </dl>
      <dl className="aprj-facts">
        <dt>Issuer</dt><dd>{bond.issuer ?? "Issuer not in the register"}</dd>
        <dt>Held in</dt><dd>{bond.portfolios.map((p) => p.name).join(", ") || "No portfolio now"}</dd>
        <dt>Last report</dt><dd>{bond.last_report ? <>{bond.last_report.title}{bond.last_report.published_at && `, ${dayMonth(bond.last_report.published_at)}`}</> : "None in ARP"}</dd>
        {bond.report_due && !bond.report_overdue && !bond.report_in && !row.accepted && <><dt>Next report due</dt><dd>{dayMonth(bond.report_due)}</dd></>}
      </dl>
      {shared && <p>The report covers all bonds of {bond.issuer}.</p>}
      <ReportMissing project={project} bond={bond} />
      {!hasFields && <SchemaNeeded project={project} />}
      {report && <UseOfProceeds report={report} />}
      {values.length > 0 && <Values values={values} picked={picked?.cell.field_id} onPick={pick} />}
    </>
  );
}
