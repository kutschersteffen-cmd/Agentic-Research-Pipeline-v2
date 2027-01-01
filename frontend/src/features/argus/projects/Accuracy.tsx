import { Fragment, useState } from "react";
import { CellSource } from "./CellSource";
import { useListSearch } from "../../../lib/useListSearch";
import { CAUSES, foundShare, rightShare } from "../../../lib/accuracy";
import type { Measured, OpenError } from "../../../types";

const NEXT: Record<OpenError["fix"], string> = { proposal: "Proposal below", wording: "Ask a model", person: "A person" };

function Group({ label, tally }: { label: string; tally: Measured["learning"] }) {
  const checked = tally.found + tally.missed;
  if (checked + tally.wrong === 0) return null;
  return (
    <tr>
      <th scope="row">{label}</th>
      <td className="mono">{checked}</td>
      <td className="mono">{foundShare(tally)}</td>
      <td className="mono">{rightShare(tally)}</td>
      <td className="mono">{tally.sure_wrong}</td>
    </tr>
  );
}

/** What the newest run got right against the values people checked, and what each error comes from. */
export function Accuracy({ measured, errors, fieldName }: { measured: Measured; errors: OpenError[]; fieldName: (fieldId: string) => string }) {
  // A right value that waits for a person is no error: it comes last.
  const causes = (Object.entries(measured.causes) as [OpenError["cause"], number][]).sort(([a, n], [b, m]) => Number(a === "unsure") - Number(b === "unsure") || m - n);
  return (
    <>
      <section aria-labelledby="aprj-acc">
        <h2 id="aprj-acc" className="aprj-sub">Accuracy of the newest run</h2>
        <div className="wb-scroll" role="region" aria-label="Accuracy" tabIndex={0}>
          <table className="plain-table aprj-variants">
            <thead>
              <tr><th scope="col">Checked values</th><th scope="col">Number</th><th scope="col">Found</th><th scope="col">Right</th><th scope="col">Wrong without review</th></tr>
            </thead>
            <tbody>
              <Group label="Learned from" tally={measured.learning} />
            </tbody>
          </table>
        </div>
        <p className="muted">{measured.companies} {measured.companies === 1 ? "company" : "companies"} with checked values.</p>
      </section>
      {causes.length > 0 && (
        <section aria-labelledby="aprj-acc-causes">
          <h2 id="aprj-acc-causes" className="aprj-sub">What keeps it from 100 %</h2>
          <ul className="aprj-prop-change">
            {causes.map(([cause, n]) => <li key={cause}><span className="mono">{n}</span> {CAUSES[cause]}</li>)}
          </ul>
          <OpenErrors runId={measured.run_id} errors={errors} fieldName={fieldName} />
        </section>
      )}
    </>
  );
}

function OpenErrors({ runId, errors, fieldName }: { runId: string; errors: OpenError[]; fieldName: (fieldId: string) => string }) {
  const [open, setOpen] = useState<OpenError | null>(null);
  const { shown, search } = useListSearch(errors, (e) => `${e.company} ${fieldName(e.field_id)} ${CAUSES[e.cause]}`, "Search the errors");
  return (
    <>
      {search}
      <div className="scroll-box aprj-dry" role="region" aria-label="Errors" tabIndex={0}>
        <table className="plain-table">
          <thead>
            <tr><th scope="col">Company and field</th><th scope="col">In the report</th><th scope="col">Read</th><th scope="col">Cause</th><th scope="col">Next step</th></tr>
          </thead>
          <tbody>
            {shown.map((e, n) => (
              <Fragment key={n}>
              <tr>
                <th scope="row">{e.company}<small className="aprj-route">{fieldName(e.field_id)}</small></th>
                <td className="mono">{e.item_key ? <button type="button" className="link-button" aria-expanded={open === e} onClick={() => setOpen(open === e ? null : e)}>{e.expected}</button> : e.expected}</td>
                <td className="mono">{e.read ?? "–"}</td>
                <td className="aprj-dry-cell">{CAUSES[e.cause]}{e.detail && <small className="aprj-route">{e.detail}</small>}</td>
                <td>{NEXT[e.fix]}</td>
              </tr>
              {open === e && <tr><td colSpan={5}><CellSource cell={{ run_id: runId, item_key: e.item_key }} /></td></tr>}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
