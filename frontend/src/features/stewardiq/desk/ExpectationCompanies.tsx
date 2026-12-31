import { useContext, useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { PanelHideContext } from "../../../lib/contextPanel";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { Switch } from "../voting/Switch";
import { Waiting } from "./DeskPage";
import { millions } from "./engagementList";
import { engagementPath } from "./engagements";
import { StageDots } from "./StageDots";
import { guidelinePath, RESULTS, valueText, type CompanyResult, type Expectation, type Result } from "./standards";
import { standards, useExpectationCompanies, useStandardsChange } from "./standardsApi";
import { DayField } from "../../../components/DayField";
import { Icon } from "../../../components/Icon";

const ROWS_DRAWN = 300; // of the many held companies; the search brings up the rest
const today = (): string => new Date().toISOString().slice(0, 10);

function RecordResult({ expectation, company, onClose }: { expectation: Expectation; company: CompanyResult; onClose: () => void }) {
  const [result, setResult] = useState<"met" | "not_met" | null>(null);
  const [found, setFound] = useState("");
  const [checked_on, setDay] = useState(today);
  const save = useStandardsChange();
  return (
    <SidePanel title="Record result" tab="Result" onClose={onClose}>
      <form className="co-form dk-form" onSubmit={(e) => { e.preventDefault(); if (result) save.mutate(() => standards.check(expectation.id, { company_uuid: company.company_uuid, result, found, checked_on }), { onSuccess: onClose }); }}>
        <h3>{company.name}</h3>
        <p>{expectation.text}</p>
        <fieldset className="co-stack">
          <legend>Result</legend>
          {(["met", "not_met"] as const).map((r) => <label key={r}><input type="radio" name="result" required checked={r === result} onChange={() => setResult(r)} />{RESULTS[r]}</label>)}
        </fieldset>
        <label className="field-label">What was found<textarea rows={3} required value={found} onChange={(e) => setFound(e.target.value)} /></label>
        <label className="field-label">Checked on<DayField required max={today()} value={checked_on} onChange={setDay} /></label>
        {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
        <div className="row-actions">
          <button type="submit" className="btn-primary" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </SidePanel>
  );
}

type TableProps = { rows: CompanyResult[]; valueName: string; onRecord: ((company: CompanyResult) => void) | null };

function CompanyRows({ rows, valueName, onRecord }: TableProps) {
  const { shown, search } = useListSearch(rows, (c) => [c.name, valueText(c.value)].join(" "), "Search companies", rows.length > 10);
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Companies">
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Company</th><th scope="col">{valueName}</th><th scope="col" className="r">Held, €m</th><th scope="col">Engagement</th>{onRecord && <th scope="col" aria-label="Action" />}</tr></thead>
          <tbody>
            {shown.slice(0, ROWS_DRAWN).map((c) => (
              <tr key={c.company_uuid}>
                <td><a href={`#/companies/${c.company_uuid}/stewardship`}>{c.name}</a></td>
                <td className="dk-of">{valueText(c.value, c.unit)}{c.source && <small>{c.source}</small>}{c.checked_by && c.checked_on && <small>{c.checked_by}, {dayMonth(c.checked_on)}</small>}</td>
                <td className="r dk-held">{millions(c.held_eur)}</td>
                <td className="dk-of">{c.engagement_id ? <a href={engagementPath(c.engagement_id)}>{c.stage ? <StageDots stage={c.stage} /> : "Information talk"}</a> : <span className="muted">None</span>}</td>
                {onRecord && <td>{(c.checked_by || c.result === "not_checked") && <button type="button" className="link-button" aria-label={`Record a result for ${c.name}`} onClick={() => onRecord(c)}>Record</button>}</td>}
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length > ROWS_DRAWN && <p className="muted">The first {ROWS_DRAWN} of {shown.length.toLocaleString("en")}. Search for the others.</p>}
      </div>
    </div>
  );
}

const ORDER: Result[] = ["not_met", "not_checked", "met"];

/** Which of our companies do not meet an expectation, with the value, and which nobody has checked yet. */
export function ExpectationCompanies({ expectation: e }: { expectation: Expectation }) {
  const companies = useExpectationCompanies(e.id);
  const [picked, setPicked] = useState<Result | null>(null);
  const [recording, setRecording] = useState<CompanyResult | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const mayChange = useMe()?.role !== "viewer";
  const linked = !!(e.rule || e.manual);
  const rows = companies.data ?? [];
  const of = (result: Result) => rows.filter((c) => c.result === result);
  const result = picked ?? ORDER.find((r) => of(r).length > 0) ?? "not_met";
  return (
    <>
      <p className="dk-back"><a href={guidelinePath(e.id)}>Guidelines</a></p>
      <h2 className="dk-goal">{e.text}</h2>
      {!linked && <p className="muted">Not linked yet. No company is checked against it.</p>}
      <Waiting query={companies} />
      {companies.data && (
        <>
          <div className="pf-filters dk-bar"><Switch label="Result" options={Object.fromEntries(ORDER.map((r) => [r, `${RESULTS[r]}, ${of(r).length.toLocaleString("en")}`])) as Record<Result, string>} value={result} onChange={setPicked} /></div>
          {of(result).length === 0 ? <p className="muted">None.</p>
            : <CompanyRows key={result} rows={of(result)} valueName={e.rule ? e.checked_with ?? "Value" : "What was found"} onRecord={mayChange && linked ? setRecording : null} />}
        </>
      )}
      {recording && <RecordResult key={recording.company_uuid} expectation={e} company={recording} onClose={() => { setRecording(null); hidePanel(); }} />}
    </>
  );
}
