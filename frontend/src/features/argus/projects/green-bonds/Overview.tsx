import { dayMonth } from "../../../../lib/issuer360";
import { projectHref } from "../../../../lib/argusProjects";
import type { Project } from "../../../../types";
import { Figure, NewestRuns, useProjectRuns } from "../ProjectOverview";
import { SearchList } from "../SearchList";
import { usePhone } from "../Missing";
import { StartRun } from "../StartRun";
import { heldText, type Followed } from "./figures";
import { BondName, MissingReports, SchemaNeeded, Status, UseBar, UseWords } from "./shared";
import { useGreenBonds } from "./useGreenBonds";
import "./greenBonds.css";
import { LoadError } from "../../../../components/LoadError";

function heldTotal(rows: Followed[]): string {
  const held = rows.map((r) => r.bond.held_eur);
  return held.some((h) => h === null) ? "Market value not known for every bond" : `${heldText(held.reduce<number>((sum, h) => sum + h!, 0))} held`;
}

/** Per bond the allocated proceeds by use. */
function Proceeds({ project, rows }: { project: Project; rows: Followed[] }) {
  return (
    <section aria-labelledby="gbo-proceeds">
      <h2 id="gbo-proceeds" className="aprj-sub">Allocated proceeds by use</h2>
      <SearchList label="Bonds" items={rows} text={(r) => `${r.bond.name} ${r.bond.issuer ?? ""}`}>
        {(shown) => (
          <ul className="gbo-proceeds">
            {shown.map((r) => (
              <li key={r.bond.security_id}>
                <BondName project={project} row={r} />
                {r.report?.uses.length ? <div><UseBar uses={r.report.uses} /><UseWords uses={r.report.uses} /></div> : <span className="muted">No approved use of proceeds</span>}
                <Status project={project} row={r} />
              </li>
            ))}
          </ul>
        )}
      </SearchList>
    </section>
  );
}

function NextSteps({ project, rows, open }: { project: Project; rows: Followed[]; open: number }) {
  if (open === 0 && !rows.some((r) => r.bond.report_overdue)) return null;
  return (
    <section aria-labelledby="gbo-next">
      <h2 id="gbo-next" className="aprj-sub">Next steps</h2>
      <div className="wb-scroll" role="group" aria-label="Next steps" tabIndex={0}>
        <table className="plain-table gbo-steps">
          <tbody>
            {open > 0 && <tr><td><strong>Review {open} {open === 1 ? "value" : "values"}</strong></td><td><a href={projectHref(project.project_id, "review")}>Open Review</a></td></tr>}
            <MissingReports project={project} rows={rows} />
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Reports that are not due yet and have not come. */
function Expected({ rows }: { rows: Followed[] }) {
  const next = rows.filter(({ bond, accepted }) => bond.report_due && !bond.report_overdue && !bond.report_in && !accepted).sort((a, b) => a.bond.report_due!.localeCompare(b.bond.report_due!));
  if (next.length === 0) return null;
  return (
    <section aria-labelledby="gbo-expected">
      <h2 id="gbo-expected" className="aprj-sub">Reports expected next</h2>
      <div className="wb-scroll" role="group" aria-label="Reports expected next" tabIndex={0}>
        <table className="plain-table">
          <thead><tr><th scope="col">Bond</th><th scope="col">Due</th></tr></thead>
          <tbody>{next.map(({ bond }) => <tr key={bond.security_id}><td>{bond.name}</td><td className="mono">{dayMonth(bond.report_due)}</td></tr>)}</tbody>
        </table>
      </div>
    </section>
  );
}

/** `#/argus/projects/green-bonds`, once the project has values. */
export function GreenBondsOverview({ project }: { project: Project }) {
  const phone = usePhone();
  const { rows, hasFields, loading, error } = useGreenBonds(project);
  const { runs } = useProjectRuns(project.project_id);
  if (loading) return <p className="muted loading" role="status">Loading…</p>;
  if (error) return <LoadError what="The bonds" error={error} />;
  const open = [...new Map(rows.map((r) => [r.bond.company_id, r.open])).values()].reduce((sum, n) => sum + n, 0); // two bonds can share an issuer
  const missing = rows.filter((r) => r.bond.report_overdue).length;
  return (
    <div className="aprj-body">
      <div className="page-sub"><p className="page-what">{rows.length > 0 ? heldTotal(rows) : <>No bond picked yet. {phone ? "Pick bonds in Setup on a computer." : <a href={projectHref(project.project_id, "setup")}>Pick bonds in Setup</a>}</>}</p><div className="scr-actions"><StartRun project={project} /></div></div>
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label="Bonds followed" value={String(rows.length)} href={projectHref(project.project_id, "results")} />
        <Figure label="Reports read" value={`${rows.filter((r) => r.readUpTo !== null).length} of ${rows.length}`} />
        <Figure label="Needs you" value={String(open)} href={projectHref(project.project_id, "review")} need={open > 0} />
        <Figure label="Reports missing" value={String(missing)} need={missing > 0} />
      </dl>
      {!hasFields && <SchemaNeeded project={project} />}
      {hasFields && rows.length > 0 && <Proceeds project={project} rows={rows} />}
      <div className="gbo-two"><NextSteps project={project} rows={rows} open={open} /><Expected rows={rows} /></div>
      <NewestRuns project={project} runs={runs} />
    </div>
  );
}

/** Above `Get started`: the schema the project needs, and reports that are already overdue. */
export function GreenBondsNotice({ project }: { project: Project }) {
  const { rows, hasFields, loading, error } = useGreenBonds(project);
  if (loading || error) return null;
  return <>{!hasFields && <SchemaNeeded project={project} link={false} />}<NextSteps project={project} rows={rows} open={0} /></>;
}
