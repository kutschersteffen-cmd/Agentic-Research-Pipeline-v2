import { LoadError } from "../../../../../components/LoadError";
import type { Project } from "../../../../../types";
import { SearchList } from "../../SearchList";
import { Calculation } from "./Calculation";
import { Changes } from "./Changes";
import { CheckFigures } from "./CheckFigures";
import { ImpactBond } from "./ImpactBond";
import { DownloadFile } from "./DownloadFile";
import { fileUrl, useImpact, type BondState, type Portfolio } from "./impactApi";
import { ListPicker, listHref, useChosen, type Chosen } from "./ListPicker";
import { ReportFinds } from "./ReportFinds";
import { SavedResults } from "./SavedResults";
import { amountText, LEVELS, millions, shareText, STATES } from "./words";
import "./impact.css";

type View = "bonds" | "calculation" | "check" | "changes" | "reports" | "saved";
const VIEWS: [View, string][] = [["bonds", "By bond"], ["calculation", "Calculation"], ["check", "Check figures"], ["changes", "Changes"], ["reports", "New reports"], ["saved", "Saved results"]];

function ByBond({ project, chosen, state }: { project: Project; chosen: Chosen; state: BondState | null }) {
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const { data, error } = useImpact(at.portfolio, at.day);
  if (error) return <LoadError what="The bonds" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const bonds = state ? data.bonds.filter((b) => b.state === state) : data.bonds;
  return (
    <>
      <div className="aprj-results-head">
        <label className="field-label inline-label">Status
          <select value={state ?? ""} onChange={(e) => { window.location.hash = listHref(project, "results", at, e.target.value ? { state: e.target.value } : {}); }}>
            <option value="">All {data.bonds.length} bonds</option>
            {data.by_state.map((s) => <option key={s.state} value={s.state}>{STATES[s.state].name} ({s.bonds})</option>)}
          </select>
        </label>
        <div className="scr-actions"><DownloadFile label="Export Excel" url={fileUrl.workbook(at.portfolio, at.day)} name={`green-bonds-${at.day}.xlsx`} /></div>
      </div>
      <SearchList label="Bonds" items={bonds} text={(b) => `${b.name} ${b.issuer ?? ""} ${b.isin ?? ""}`}>
        {(shown) => (
          <table className="plain-table gbo-table">
            <thead>
              <tr>
                <th scope="col">Bond</th><th scope="col" className="gbo-num aprj-wide-only">Nominal</th><th scope="col" className="gbo-num aprj-wide-only">Of portfolio</th>
                <th scope="col" className="gbo-num">Avoided CO₂, t a year</th><th scope="col" className="aprj-wide-only">Report covers</th><th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((b) => (
                <tr key={b.security_id}>
                  <td><span className="gbo-name"><a href={listHref(project, "results", at, { bond: b.security_id })}>{b.name}</a><small className="muted mono">{b.isin}</small></span></td>
                  <td className="mono gbo-num aprj-wide-only">{b.currency} {millions(b.nominal)}</td>
                  <td className="mono gbo-num aprj-wide-only">{shareText(b.share_of_volume)}</td>
                  <td className="mono gbo-num">{b.measures.ghg_avoided ? amountText(b.measures.ghg_avoided.amount) : "–"}</td>
                  <td className="aprj-wide-only">{b.level ? LEVELS[b.level] : "–"}</td>
                  <td><span data-need={STATES[b.state].need}>{STATES[b.state].name}</span>{b.doubtful > 0 && <small className="gbo-under" data-need>Look at the figures again</small>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
      <p className="muted">The amount is what the portfolio holds of the reported figure. A dash means no figure that counts, not zero.</p>
    </>
  );
}

/** `#/argus/projects/green-bonds/results[?portfolio=&day=&view=calculation|check|changes|reports|saved&state=&bond=]`: the bonds of one list, one bond, how the total adds up, the figures to check, the changes since another list, the reports the web search found, or the saved results. */
export function ImpactResults({ project, portfolios, search }: { project: Project; portfolios: Portfolio[]; search: string }) {
  const chosen = useChosen(portfolios, search);
  const params = new URLSearchParams(search);
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const bond = params.get("bond");
  if (bond) return <div className="aprj-body"><ImpactBond key={bond} project={project} chosen={chosen} securityId={bond} /></div>;
  const view = VIEWS.find(([v]) => v === params.get("view"))?.[0] ?? "bonds";
  const state = (Object.keys(STATES) as BondState[]).find((s) => s === params.get("state")) ?? null;
  const more: Record<string, string> = view === "bonds" ? {} : { view };
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">
        <div className="seg" role="group" aria-label="View">
          {VIEWS.map(([v, label]) => <button key={v} type="button" aria-pressed={view === v} onClick={() => { window.location.hash = listHref(project, "results", at, v === "bonds" ? {} : { view: v }); }}>{label}</button>)}
        </div>
        <ListPicker portfolios={portfolios} chosen={chosen} onChoose={(portfolio, day) => { window.location.hash = listHref(project, "results", { portfolio, day }, more); }} />
      </div>
      {view === "bonds" && <ByBond project={project} chosen={chosen} state={state} />}
      {view === "calculation" && <Calculation key={`${at.portfolio} ${at.day}`} project={project} chosen={chosen} />}
      {view === "check" && <CheckFigures key={`${at.portfolio} ${at.day}`} project={project} chosen={chosen} asked={params.get("page")} />}
      {view === "changes" && <Changes project={project} chosen={chosen} />}
      {view === "reports" && <ReportFinds />}
      {view === "saved" && <SavedResults portfolio={chosen.portfolio.portfolio_id} />}
    </div>
  );
}
