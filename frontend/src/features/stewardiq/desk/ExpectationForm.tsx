import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { DeskForm, Field } from "./DeskForm";
import { THEME_IDS, type ThemeId } from "./engagementList";
import { editBody, GUIDELINES, guidelinePath, SECTORS, type Expectation } from "./standards";
import { standards, useStandardsChange, useThemeNames } from "./standardsApi";
import { useFields } from "./useFields";

/** `Add expectation` and `Edit`. How it is checked is set apart, in its panel. */
export function ExpectationForm({ expectation: e }: { expectation?: Expectation }) {
  const names = useThemeNames();
  const navigate = useNavigate();
  const { form, bind } = useFields({ theme: e?.theme_id ?? "", text: e?.text ?? "", objective: e?.objective ?? "", measured_by: e?.measured_by ?? "" });
  const [sectors, setSectors] = useState(e?.sectors ?? []);
  const save = useStandardsChange();
  const back = () => void navigate((e ? guidelinePath(e.id) : GUIDELINES).slice(1));
  const body = { text: form.text, objective: form.objective, measured_by: form.measured_by, theme_id: (form.theme || null) as ThemeId | null, sectors };
  const offered = [...SECTORS, ...sectors.filter((s) => !SECTORS.includes(s))];
  const toggle = (sector: string) => setSectors(offered.filter((s) => (s === sector ? !sectors.includes(s) : sectors.includes(s))));
  return (
    <>
      <p className="dk-back"><a href={e ? guidelinePath(e.id) : GUIDELINES}>Guidelines</a></p>
      <DeskForm list={GUIDELINES} title={e ? "Edit expectation" : "Add expectation"} save="Save" pending={save.isPending} error={save.error} onCancel={back}
        onSave={() => save.mutate(() => (e ? standards.edit(e.id, editBody(e, body)) : standards.add(body)), { onSuccess: back })}>
        <Field label="Theme"><select {...bind("theme")}><option value="">No theme</option>{THEME_IDS.map((id) => <option key={id} value={id}>{names[id]}</option>)}</select></Field>
        <Field label="What we expect" note={e?.checked_with ? "With a new text, results people recorded no longer count." : undefined}><textarea rows={2} required placeholder="One sentence" {...bind("text")} /></Field>
        <fieldset className="dk-themes">
          <legend>Applies to</legend>
          <label><input type="checkbox" checked={sectors.length === 0} onChange={() => setSectors([])} />All companies</label>
          {offered.map((s) => <label key={s}><input type="checkbox" checked={sectors.includes(s)} onChange={() => toggle(s)} />{s}</label>)}
        </fieldset>
        <Field label="Objective for the company"><textarea rows={2} placeholder="Starts with a verb" {...bind("objective")} /></Field>
        <Field label="Measured by"><textarea rows={2} placeholder="What we look at" {...bind("measured_by")} /></Field>
      </DeskForm>
      <p className="muted dk-below">{e ? "Open engagements keep their goals. The new text is offered for new ones." : "Voting guidelines are written in Proxy Desk and appear here once they are released."}</p>
    </>
  );
}
