import { useEffect, useState } from "react";
import { api } from "../api/client";
import { FileLink } from "../components/FileLink";
import { ReviewControls, decisionLabel } from "../components/ReviewControls";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { WalkthroughLink } from "../components/WalkthroughLink";
import { decisionOptions, detailHref } from "../lib/argusDetail";
import { TRANSITION_PLAN_TEMPLATE, earlierFailedLine, flowReviewHref, groupByCompany, notInRun, onlyNeedsYou, periodText, walkTalkLine } from "../lib/argusFlow";
import type { ArgusFlow as Flow, DataPointSchema, TransitionPlanIndicatorDef } from "../types";
import { citationSource } from "../lib/citationSource";
import { useResultRows, type Row } from "./argusResultsData";

/** The row a "How was this found?" link belongs to, named for a screen reader. */
const walkRow = (r: { field: string; period?: string | null; company: string }) => [r.field, r.period, r.company].filter(Boolean).join(", ");

/** Step 5: every value of the flow's run with its decision; what needs a person first, decided in place. */
export function ArgusResults({ flow }: { flow: Flow }) {
  const runId = flow.run_id!;
  const { rows, inRun, decisions, error, earlierFailed, records, load } = useResultRows(flow);
  const [mineOnly, setMineOnly] = useState(false);
  const [source, setSource] = useState<ActiveSource | null>(null);
  /** The row whose source is open: marked in the list by its background. */
  const [selected, setSelected] = useState<string | null>(null);
  const [schema, setSchema] = useState<DataPointSchema | null>(null);
  const [indicators, setIndicators] = useState<TransitionPlanIndicatorDef[] | null>(null);
  const choice = flow.schema_choice;
  const transitionPlan = choice?.kind === "schema" && choice.schema_id === TRANSITION_PLAN_TEMPLATE;

  useEffect(() => {
    if (choice?.kind !== "schema" || !choice.schema_id || !choice.version) return;
    api.getSchema(choice.schema_id, choice.version).then(setSchema, () => setSchema(null));
    if (transitionPlan) api.getTransitionPlanIndicators().then(setIndicators, () => setIndicators(null));
  }, [choice?.kind, choice?.schema_id, choice?.version, transitionPlan]);

  // the viewer opens below the table: bring it into view, or the click looks like it did nothing
  useEffect(() => {
    if (source) document.querySelector(".argus-results .source-panel")?.scrollIntoView({ block: "nearest" });
  }, [source]);

  if (!rows) return error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>;
  const shown = mineOnly ? onlyNeedsYou(rows) : rows;
  const isRejected = (r: Row) => decisions[r.runId]?.[r.key]?.decision === "reject";
  // the counts in a header are the company's, with the filter on too; the filter only thins the rows under it
  const groups = groupByCompany(rows, isRejected).filter((g) => !mineOnly || g.open > 0).map((g) => (mineOnly ? { ...g, rows: onlyNeedsYou(g.rows) } : g));
  const tickers = new Map(records.map((r) => [r.company_id, r.ticker]));
  // the transition-plan template's field names are indicator ids: its question says what was asked
  const question = new Map(transitionPlan ? (schema?.fields ?? []).map((f) => [f.name, f.description]) : []);
  const missing = notInRun(flow.companies, inRun, flow.repeat, flow.repeat_rows);
  const rowId = (r: Row) => `${r.runId}/${r.key}`;
  const showSource = (r: Row, s: ActiveSource) => {
    setSelected(rowId(r));
    setSource(s);
  };
  const open = (r: Row) => {
    const src = citationSource(r.citation);
    if (src) showSource(r, src);
  };

  return (
    <section className="argus-results" aria-label="Results">
      <div className="argus-results-head">
        <label className="argus-mine">
          <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} /> Only what needs me
        </label>
        <FileLink className="button-link" url={api.exportRunCsvUrl(runId)} name={`${runId}.csv`}>Download CSV</FileLink>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {earlierFailed.map((id) => <p key={id} className="error-text" role="alert">{earlierFailedLine(id)}</p>)}
      {missing.length > 0 && (
        <p className="muted" role="note">
          This run covers {flow.companies.length - missing.length} of {flow.companies.length} companies. Not in it:{" "}
          {missing.map((m, i) => (
            <span key={m.name}>
              {i > 0 && ", "}
              {m.name}
              {m.earlier && (
                <>
                  {" "}(kept from the extraction of {m.earlier.date}, <a href={flowReviewHref(choice && { kind: choice.kind, profile: choice.profile ?? undefined }, m.earlier.run_id)}>open</a>)
                </>
              )}
            </span>
          ))}
          . To extract a missing company, go back to step 3; a draft schema runs on one company until it is released.
        </p>
      )}
      {transitionPlan && indicators && records.length > 0 && (
        <ul className="argus-walk-talk" aria-label="Indicators by company">
          {records.map((r) => (
            <li key={r.company_id}>
              {r.name}: {walkTalkLine(r, indicators)}
            </li>
          ))}
        </ul>
      )}
      <div className="split-review argus-results-split">
        <div className="split-review-main">
          <div className="table-wrap">
            <table className="data-table stack-on-phone" aria-label="Extracted values">
              <thead>
                <tr>
                  <th scope="col"><span className="visually-hidden">Company</span></th>
                  <th scope="col">Field</th>
                  <th scope="col">Period</th>
                  <th scope="col">Value</th>
                  <th scope="col">Source</th>
                  <th scope="col">Decision</th>
                </tr>
              </thead>
              {groups.map((g) => (
                <tbody key={g.key} className="argus-group">
                  <tr className="argus-group-head">
                    <th scope="rowgroup" colSpan={6}>
                      <span className="argus-group-name">{g.company}</span>
                      {tickers.get(g.companyId) && <span className="argus-group-ticker">{tickers.get(g.companyId)}</span>}
                      <span className="argus-group-count">
                        {g.open > 0 && <><span className="await-text">{g.open} open</span> · </>}{g.approved} approved{g.rejected > 0 && ` · ${g.rejected} rejected`}
                      </span>
                    </th>
                  </tr>
                  {g.rows.map((r) => (
                    <tr key={rowId(r)} aria-current={selected === rowId(r) ? "true" : undefined} className={r.item ? "argus-row-await" : undefined}>
                      <td data-label="Company">
                        <span className="visually-hidden">{r.company}</span>
                        {r.kept && <span className="xbrl-sub">kept from the extraction of {r.kept}</span>}
                      </td>
                      <td data-label="Field">
                        <span>
                          <span className={`argus-mark${r.item ? " await-text" : isRejected(r) ? " argus-mark-rejected" : ""}`} aria-hidden="true" />
                          {question.get(r.field) ? <>{question.get(r.field)} <span className="mono muted">{r.field}</span></> : r.field}
                        </span>
                      </td>
                      <td data-label="Period" className="argus-period">{periodText(r.period)}</td>
                      <td data-label="Value">
                        {r.accepted !== undefined ? <>Accepted: {r.accepted}<br />New: {r.value}</> : r.value}
                      </td>
                      <td data-label="Source">
                        {r.citation?.company_id && r.citation.source_filename ? (
                          <button type="button" className="link-button" onClick={() => open(r)}>
                            {r.citation.page ? `p. ${r.citation.page}` : r.citation.source_filename}
                          </button>
                        ) : "—"}
                      </td>
                      <td data-label="Decision">
                        {r.item ? (
                          <ReviewControls
                            runId={r.runId}
                            itemKey={r.key}
                            item={r.item}
                            onDone={() => void load()}
                            onOpenSource={(s) => showSource(r, s)}
                            extra={<>{!r.companyLevel && <a className="argus-detail-link" href={detailHref(flow.flow_id, r.key)}>Review →</a>}{r.walkthrough && <WalkthroughLink href={r.walkthrough} row={walkRow(r)} />}</>}
                            {...decisionOptions(r)}
                          />
                        ) : decisions[r.runId]?.[r.key] ? decisionLabel(decisions[r.runId][r.key]) : "No review needed"}
                        {!r.item && !r.companyLevel && <a className="argus-detail-link" href={detailHref(flow.flow_id, r.key)}>Details →</a>}
                        {r.walkthrough && !r.item && <WalkthroughLink href={r.walkthrough} row={walkRow(r)} />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
          {shown.length === 0 && (
            <p className="muted">{mineOnly ? "Nothing waits on you in this run." : "This run has no values yet."}</p>
          )}
        </div>
        {source && <SourcePanel source={source} onClose={() => { setSource(null); setSelected(null); }} />}
      </div>
    </section>
  );
}
