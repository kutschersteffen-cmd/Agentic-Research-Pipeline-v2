import { activatable } from "../../../lib/activatable";
import { MARKER, caseText, gapText, printedText, stateText, valueText, type CalcResult } from "../../../lib/argusCalculations";

/** What a company's row says about its state: the word with a square in the colour of the state (DESIGN.md, "Signal and status"). */
export function State({ r, ways }: { r: CalcResult; ways: number }) {
  const own = caseText(r);
  return (
    <span className="calc-state" data-marker={MARKER[r.state]}>
      <span>
        {own && r.case_id ? <>{own}{r.state !== "calculated" && <small className="calc-word">{stateText(r, ways)}</small>}</> : <span className="calc-word">{stateText(r, ways)}</span>}
        {own && !r.case_id && <small className="calc-case-tag">{own}</small>}
        {own && r.case_id && r.open_case && <small className="calc-case-tag">Another case waits for approval</small>}
      </span>
    </span>
  );
}

/** The companies of one year: what the formula gives, what the report printed, the gap between the two and the state. While a draft
 * differs from the release, `was <value>` stands under a value that changes. */
export function CompanyTable({ rows, names, ways, chosen, was, pick }: {
  rows: CalcResult[]; names: Map<string, string>; ways: number; chosen: string | null;
  /** The released value of a row, when the draft differs from the release and this row's value changes with it. */
  was: (r: CalcResult) => string | null; pick: (companyId: string) => void;
}) {
  const printed = rows.some((r) => r.printed !== null && r.printed !== undefined);
  return (
    <div className="wb-scroll calc-table" role="region" aria-label="Companies" tabIndex={0}>
      <table className="plain-table phone-rows">
        <thead>
          <tr><th scope="col">Company</th><th scope="col" className="calc-num r">Calculated</th>{printed && <><th scope="col" className="calc-num r">Printed</th><th scope="col" className="calc-num r">Gap</th></>}<th scope="col">State</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const before = was(r);
            const name = names.get(r.company_id) ?? r.company_id;
            return (
              <tr key={r.company_id} aria-selected={r.company_id === chosen} {...activatable(() => pick(r.company_id))}>
                <td><span className="calc-name">{name}</span></td>
                <td data-label="Calculated" className="calc-num r">{valueText(r)}{before !== null && <small className="calc-was">was {before || "empty"}</small>}</td>
                {printed && <><td data-label="Printed" className="calc-num r">{printedText(r)}</td><td data-label="Gap" className="calc-num r">{r.parts ? "" : gapText(r.gap)}</td></>}
                <td data-label="State"><State r={r} ways={ways} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
