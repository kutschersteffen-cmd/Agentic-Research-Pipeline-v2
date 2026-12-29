import { useMemo } from "react";
import { useContextSelection, type PanelSelection } from "../../../lib/contextPanel";
import { numberText, stateText, valueText, type CalcInput, type CalcResult } from "../../../lib/argusCalculations";
import { State } from "./CompanyTable";

const reviewHref = (i: CalcInput) => `#/argus/review/${encodeURIComponent(i.run_id!)}/${encodeURIComponent(i.item_key!)}`;
/** A value a person has not decided yet: ARP does not count it. */
const isOpen = (i: CalcInput) => i.status === "needs_you" || i.status === "unreviewed";

function Input({ i }: { i: CalcInput }) {
  const found = i.status !== null;
  const value = typeof i.value === "number" ? numberText(i.value, i.unit) : typeof i.value === "boolean" ? (i.value ? "yes" : "no") : i.value ?? "";
  return (
    <li className="calc-input">
      <div><span>{i.name}</span><span className="mono">{found ? value : "missing"}</span></div>
      <div className="muted">
        {!found && "Not found in the report"}
        {found && isOpen(i) && <>Not reviewed yet{i.run_id && i.item_key && <> · <a href={reviewHref(i)}>Review</a></>}</>}
        {found && !isOpen(i) && (i.origin === "own" ? "Own value" : "Read from the report")}
      </div>
    </li>
  );
}

/** A company's calculated value in the right panel: the value, its working, its state and the inputs it was made from. */
export function useCompanyPanel(name: string | null, result: CalcResult | null, ways: number, title: string) {
  const selection = useMemo<PanelSelection | null>(() => {
    if (!name) return null;
    return {
      title: name, detail: title, tabs: {},
      panes: [{
        id: "value", label: "Value",
        content: !result ? <p className="muted loading" role="status">Loading…</p> : (
          <div className="calc-panel">
            <p className="calc-big">{valueText(result) || "No value"}</p>
            {result.parts && <ul className="calc-lines">{result.parts.map((p) => <li key={p.name}><span>{p.name}</span><b>{numberText(p.share, "%")}</b></li>)}</ul>}
            {result.worked && <p className="calc-work mono">{result.worked}</p>}
            <p><State r={result} ways={ways} /></p>
            {result.state !== "calculated" && result.reason && stateText(result, ways) !== result.reason && <p className="muted">{result.reason}</p>}
            <h3 className="aprj-sub">Inputs</h3>
            {result.inputs.length ? <ul className="calc-inputs">{result.inputs.map((i) => <Input key={`${i.field_id}/${i.year}/${i.part ?? ""}`} i={i} />)}</ul> : <p className="muted">No input was found.</p>}
          </div>
        ),
      }],
    };
  }, [name, result, ways, title]);
  useContextSelection(selection);
}
