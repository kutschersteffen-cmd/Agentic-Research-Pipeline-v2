import { useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { LinkToData } from "./LinkToData";
import { Pairs } from "./Pairs";
import { EVERY, expectationPath, metWhen, type Expectation, type Guidelines } from "./standards";
import { standards, useStandardsChange, useThemeNames } from "./standardsApi";
import { Icon } from "../../../components/Icon";

type View = "expectation" | "link" | "versions";
const companies = (n: number): string => `${n.toLocaleString("en")} ${n === 1 ? "company" : "companies"}`;

function Data({ expectation: e }: { expectation: Expectation }) {
  if (!e.rule && !e.manual) return <p className="muted">Not linked yet. No company is checked against it.</p>;
  const how: [string, string][] = e.rule
    ? [["Fact", e.checked_with ?? e.rule.fact], ["Met when", metWhen(e.rule)]]
    : [["Checked by", e.manual!.who], ["How often", EVERY[e.manual!.every]]];
  return (
    <>
      <Pairs rows={[...how, ["Value for", e.with_value === null ? null : companies(e.with_value)], ["Not met", e.not_met === null ? null : companies(e.not_met)]]} />
      <p><a href={expectationPath(e.id, "companies")}>{e.manual ? "Companies and results" : "Companies"}</a></p>
    </>
  );
}

function Versions({ expectation: e, onBack }: { expectation: Expectation; onBack: () => void }) {
  return (
    <>
      <h3>{e.text}</h3>
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Versions">
        <table className="co-table dk-table dk-plain dk-versions">
          <thead><tr><th scope="col">Version</th><th scope="col">What changed</th><th scope="col">Since</th></tr></thead>
          <tbody>
            {e.versions.toReversed().map((v) => <tr key={v.version}><td>{v.version}</td><td>{v.what_changed}<small>{v.text}</small></td><td>{dayMonth(v.at)}<small>{v.by}</small></td></tr>)}
          </tbody>
        </table>
      </div>
      <div className="row-actions"><button type="button" className="wg-button" onClick={onBack}><Icon name="Back" />Back</button></div>
    </>
  );
}

/** `Remove` asks once more, in place. */
function Remove({ expectation: e, onRemoved }: { expectation: Expectation; onRemoved: () => void }) {
  const [asked, setAsked] = useState(false);
  const change = useStandardsChange();
  if (!asked) return <button type="button" className="wg-button" onClick={() => setAsked(true)}><Icon name="Remove" />Remove</button>;
  return (
    <div className="dk-remove">
      <p>Remove this expectation? Open engagements keep their goals.</p>
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      <div className="row-actions">
        <button type="button" className="btn-primary" disabled={change.isPending} onClick={() => change.mutate(() => standards.remove(e.id, e.version), { onSuccess: onRemoved })}><Icon name="Remove" />Remove</button>
        <button type="button" className="secondary" onClick={() => setAsked(false)}>Keep</button>
      </div>
    </div>
  );
}

type Props = { expectation: Expectation; guidelines: Guidelines; mayChange: boolean; onClose: () => void };

function Overview({ expectation: e, guidelines, mayChange, onClose, onView }: Props & { onView: (view: View) => void }) {
  const names = useThemeNames();
  const related = e.theme_id ? guidelines.voting.filter((g) => g.theme_id === e.theme_id) : [];
  return (
    <>
      <h3>{e.text}</h3>
      <Pairs rows={[["Theme", e.theme_id ? names[e.theme_id] : "No theme"], ["Applies to", e.sectors.join(", ") || "All companies"], ["Objective", e.objective], ["Measured by", e.measured_by]]} />
      <section>
        <h3>Data</h3>
        <Data expectation={e} />
        {mayChange && <button type="button" className={e.checked_with ? "wg-button dk-link-data" : "btn-primary dk-link-data"} onClick={() => onView("link")}>{e.checked_with ? "Change data link" : "Link to data"}</button>}
      </section>
      {related.length > 0 && <section><h3>Voting guidelines on this theme</h3>{related.map((g) => <p key={g.id}>{g.text}</p>)}</section>}
      <div className="row-actions">
        {mayChange && <a className="wg-button" href={expectationPath(e.id, "edit")}>Edit</a>}
        <button type="button" className="wg-button" onClick={() => onView("versions")}><Icon name="History" />Versions</button>
        {mayChange && <Remove expectation={e} onRemoved={onClose} />}
        <button type="button" className="wg-button" onClick={onClose}>Close</button>
      </div>
    </>
  );
}

/** One engagement expectation: what it says, how it is checked, and what can be done with it. */
export function ExpectationPanel(props: Props) {
  const [view, setView] = useState<View>("expectation");
  const back = () => setView("expectation");
  const title = { expectation: "Engagement expectation", link: "Link to data", versions: "Versions" }[view];
  return (
    <SidePanel title={title} tab="Guideline" onClose={props.onClose}>
      <div className="dk-profile dk-guideline">
        {view === "expectation" && <Overview {...props} onView={setView} />}
        {view === "link" && <LinkToData expectation={props.expectation} onDone={back} />}
        {view === "versions" && <Versions expectation={props.expectation} onBack={back} />}
      </div>
    </SidePanel>
  );
}
