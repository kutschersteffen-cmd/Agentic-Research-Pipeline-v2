import { projectHref } from "../../../../lib/argusProjects";
import { cellText } from "../../../../lib/argusLedger";
import { ArgusProjectResults } from "../../../../pages/ArgusProjectResults";
import type { Project } from "../../../../types";
import { Missing } from "../Missing";
import { ResultsActions } from "../ResultsActions";
import { SearchList } from "../SearchList";
import { BondPage } from "./BondPage";
import { byPortfolio, heldText, percent, tonnesText, type Followed } from "./figures";
import { BondName, SchemaNeeded, Status } from "./shared";
import { useGreenBonds } from "./useGreenBonds";
import "./greenBonds.css";
import { LoadError } from "../../../../components/LoadError";

type View = "bond" | "portfolio" | "all";
const VIEWS: [View, string][] = [["bond", "By bond"], ["portfolio", "By portfolio"], ["all", "All values"]];

function Views({ project, view }: { project: Project; view: View }) {
  const go = (to: View) => { window.location.hash = `${projectHref(project.project_id, "results")}${to === "bond" ? "" : `?view=${to}`}`; };
  return (
    <div className="wb-chips" role="group" aria-label="View">
      {VIEWS.map(([v, label]) => <button key={v} type="button" className="wb-chip-button" aria-pressed={view === v} onClick={() => go(v)}>{label}</button>)}
    </div>
  );
}

function ByBond({ project, rows }: { project: Project; rows: Followed[] }) {
  return (
    <>
      <SearchList label="Results by bond" items={rows} text={(r) => `${r.bond.name} ${r.bond.issuer ?? ""}`}>
        {(shown) => (
          <table className="plain-table gbo-table">
            <thead>
              <tr>
                <th scope="col">Bond</th><th scope="col" className="gbo-num">Held</th><th scope="col" className="gbo-num aprj-wide-only">Report</th><th scope="col" className="gbo-num aprj-wide-only">Allocated</th>
                <th scope="col" className="aprj-wide-only">Main use</th><th scope="col" className="gbo-num aprj-wide-only">Avoided CO₂ per EUR 1 million</th><th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => {
                const amount = r.report?.values.gb_allocated_amount;
                return (
                  <tr key={r.bond.security_id}>
                    <td><BondName project={project} row={r} /></td>
                    <td className="mono gbo-num">{heldText(r.bond.held_eur)}</td>
                    <td className="mono gbo-num aprj-wide-only">{r.report?.year ?? "–"}</td>
                    <td className="gbo-num gbo-amount aprj-wide-only">
                      {amount ? <><span className="mono">{cellText(amount.value, amount.unit)}</span> {amount.unit}</> : "–"}
                      {r.report?.allocated != null && <small className="muted gbo-under">{percent(r.report.allocated)} of issue size</small>}
                    </td>
                    <td className="aprj-wide-only">{r.report?.mainUse?.label ?? "–"}</td>
                    <td className="mono gbo-num aprj-wide-only">{tonnesText(r.report?.avoidedPerMillion ?? null)}</td>
                    <td><Status project={project} row={r} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </SearchList>
      <p className="muted">Avoided CO₂ is per year and as reported, divided by the issue size in euros. Issuers use different methods, so compare with care. The method is on each bond's page.</p>
    </>
  );
}

function ByPortfolio({ rows }: { rows: Followed[] }) {
  const portfolios = byPortfolio(rows);
  if (portfolios.length === 0) return <p className="scr-empty">No portfolio holds a followed bond now.</p>;
  const most = Math.max(0, ...portfolios.map((p) => p.avoidedPerMillion ?? 0));
  return (
    <>
      <SearchList label="Results by portfolio" items={portfolios} text={(p) => p.name}>
        {(shown) => (
          <table className="plain-table gbo-table">
            <thead>
              <tr>
                <th scope="col">Portfolio</th><th scope="col" className="gbo-num">Bonds</th><th scope="col" className="gbo-num aprj-wide-only">Held</th><th scope="col" className="gbo-num aprj-wide-only">With a report</th>
                <th scope="col" className="gbo-num aprj-wide-only">Allocated</th><th scope="col">Avoided CO₂ per EUR 1 million</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id}>
                  <th scope="row">{p.name}</th>
                  <td className="mono gbo-num">{p.bonds}</td>
                  <td className="mono gbo-num aprj-wide-only">{heldText(p.held)}</td>
                  <td className="mono gbo-num aprj-wide-only">{percent(p.withReport)}</td>
                  <td className="mono gbo-num aprj-wide-only">{percent(p.allocated)}</td>
                  <td><span className="gbo-measure">{p.avoidedPerMillion !== null && <span className="aprj-bar aprj-wide-only" aria-hidden="true"><i data-kind="approved" style={{ width: `${most > 0 ? (100 * p.avoidedPerMillion) / most : 0}%` }} /></span>}<span className="mono">{tonnesText(p.avoidedPerMillion)}</span></span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
      <p className="muted">Shares and avoided CO₂ are weighted with the amount held. Bonds without the figure are left out of its mean.</p>
    </>
  );
}

function BondResults({ project, view, bond }: { project: Project; view: View; bond: string | null }) {
  const data = useGreenBonds(project);
  const { rows, hasFields, loading, error } = data;
  if (loading) return <p className="muted loading" role="status">Loading…</p>;
  if (error) return <LoadError what="The bonds" error={error} />;
  if (bond) return <BondPage key={bond} project={project} data={data} securityId={bond} />;
  if (rows.length === 0) return <Missing project={project} what="No bond picked yet." />;
  return <>{!hasFields && <SchemaNeeded project={project} />}{view === "portfolio" ? <ByPortfolio rows={rows} /> : <ByBond project={project} rows={rows} />}</>;
}

/** `#/argus/projects/green-bonds/results[?view=portfolio|all][?bond=<security id>]`: the followed bonds, their portfolios, every value, or one bond. */
export function GreenBondsResults({ project, search }: { project: Project; search: string }) {
  const { rows } = useGreenBonds(project);
  const params = new URLSearchParams(search);
  const bond = params.get("bond");
  const asked = VIEWS.find(([v]) => v === params.get("view"))?.[0];
  const view = asked ?? (params.has("addon") || params.has("sector") ? "all" : "bond"); // only the table of all values has these two
  if (bond) return <div className="aprj-body"><BondResults project={project} view={view} bond={bond} /></div>;
  const views = <Views project={project} view={view} />;
  if (view === "all") return <ArgusProjectResults project={project} search={search} views={views} />;
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">{views}<ResultsActions project={project} hasRows={rows.length > 0} hasValues={rows.some((r) => r.readUpTo !== null)} /></div>
      <BondResults project={project} view={view} bond={null} />
    </div>
  );
}
