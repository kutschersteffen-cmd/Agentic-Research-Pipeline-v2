import "../themeLab.css";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { PAGES } from "../../theme-builder/address";
import { Failure, Loading, StepPage, usePick, useRights } from "../../theme-builder/parts";
import { refOf, useRunView, type ThemeState } from "../../theme-builder/themeApi";
import type { TabProps } from "../tabs";
import { shortName, valueText } from "./kinds";
import { NotRead } from "./NotRead";
import { Reading } from "./Reading";
import { ReadWith } from "./ReadWith";
import { Warnings } from "./ReviewValues";
import { ValuePanel } from "./ValuePanel";
import { isReading, nothingRead, valueKey } from "./valuesLogic";
import { downloadValues, useValues, type ValueField, type ValueRow, type ThemeValues } from "./valuesApi";

const OTHER = "other";

/** The values of the schema for every company, one activity at a time. */
export function ValuesTab({ theme }: TabProps) {
  const values = useValues(refOf(theme));
  const { canEdit } = useRights();
  const editable = canEdit && (theme.ratings.state === "draft" || theme.ratings.state === "sent_back");
  useRunView(refOf(theme)); // reads this page again when the reading of the values starts or ends
  return (
    <StepPage title={PAGES[2][1]} theme={theme} question="What do the reports say about each company?">
      <Failure of={values.error} />
      {values.isPending && <Loading />}
      {values.data && (nothingRead(values.data)
        ? <NotRead theme={theme} released={values.data.schema_version !== null} editable={editable} />
        : <><Reading view={values.data} /><ReadWith theme={refOf(theme)} view={values.data} may={editable} going={isReading(values.data)} /><Values theme={theme} view={values.data} editable={editable} /></>)}
    </StepPage>
  );
}

/** The groups of the window "Draft Schema", in its order; what has none comes after them. */
const GROUPS = ["Business activity", "Early signals", "Growth and orders", "Technology and materials"];
function groupsOf(fields: ValueField[]) {
  const names = [...new Set(fields.map((f) => f.group ?? ""))].sort((a, b) => (GROUPS.indexOf(a) + 1 || GROUPS.length + 1) - (GROUPS.indexOf(b) + 1 || GROUPS.length + 1));
  return names.map((name) => ({ name: name || "Own values", fields: fields.filter((f) => (f.group ?? "") === name) }));
}

const activitiesOf = (fields: ValueField[]) => {
  const list = [...new Map(fields.filter((f) => f.activity_id).map((f) => [f.activity_id!, f.activity ?? f.activity_id!])).entries()].map(([id, name]) => ({ id, name }));
  return fields.some((f) => !f.activity_id) ? [...list, { id: OTHER, name: "Other values" }] : list;
};

/** What a cell says: the value with its unit, or why there is none. */
function Cell({ row, field, picked, onPick }: { row: ValueRow | undefined; field: ValueField; picked: boolean; onPick: () => void }) {
  if (!row) return <span className="muted">Not read yet</span>;
  const open = row.status === "doubtful" && !row.decision;
  const text = valueText(row, field);
  return (
    <button type="button" className="tl-cell" aria-pressed={picked} onClick={onPick}>
      {open && <span className="tl-dot" role="img" aria-label="Waits for a decision" />}
      {text ? <span>{text}</span> : <span className="muted">{row.status === "error" ? "Not read" : "Not stated"}</span>}
      {row.decision?.state === "corrected" && <small>Corrected</small>}
      {row.decision?.state === "rejected" && <small>Rejected</small>}
      <Warnings of={row} />
    </button>
  );
}

function Values({ theme, view, editable }: { theme: ThemeState; view: ThemeValues; editable: boolean }) {
  const activities = activitiesOf(view.fields);
  const [chosen, setChosen] = useState<string>();
  const activity = activities.find((a) => a.id === chosen) ?? activities[0];
  const groups = groupsOf(view.fields.filter((f) => (activity?.id === OTHER ? !f.activity_id : f.activity_id === activity?.id)));
  const fields = groups.flatMap((g) => g.fields), grouped = groups.some((g) => GROUPS.includes(g.name));
  const byPair = new Map(view.rows.map((r) => [valueKey(r), r]));
  const ids = new Set(fields.map((f) => f.field_id));
  const companies = [...new Map(view.rows.filter((r) => ids.has(r.field_id)).map((r) => [r.company_id, r.name])).entries()].sort((a, b) => a[1].localeCompare(b[1]));
  const { picked, pick, close } = usePick<string>();
  const save = useMutation({ mutationFn: () => downloadValues(refOf(theme)) });
  const row = picked ? byPair.get(picked) : undefined;
  const field = row && view.fields.find((f) => f.field_id === row.field_id);
  return (
    <div className="tl-values">
      <div className="tb-actions">
        {activities.length > 1 && (
          <label className="tb-field"><span>Activity</span><select value={activity?.id} onChange={(e) => { setChosen(e.target.value); close(); }}>{activities.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        )}
        <button type="button" className="secondary" disabled={save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}><Icon name="Download" />Export values</button>
      </div>
      <Failure of={save.error} />
      {companies.length === 0 ? <p className="muted">No company of this activity has values yet.</p> : (
        <div className="tb-table-wrap tl-frame">
          <table className="tb-table tl-blocks">
            <thead>
              {grouped && <tr className="tl-heads"><td />{groups.map((g) => <th key={g.name} scope="colgroup" colSpan={g.fields.length}><span>{g.name}</span></th>)}</tr>}
              <tr><th scope="col">Company</th>{fields.map((f) => <th key={f.field_id} scope="col" aria-label={f.name}>{shortName(f)}{f.unit && <small>{f.unit}</small>}</th>)}</tr>
            </thead>
            <tbody>
              {companies.map(([id, name]) => (
                <tr key={id}>
                  <th scope="row">{name}</th>
                  {fields.map((f) => {
                    const key = valueKey({ company_id: id, field_id: f.field_id });
                    return <td key={f.field_id} data-label={shortName(f)} onClick={(e) => { if (byPair.has(key) && e.target === e.currentTarget) pick(key); }}><Cell row={byPair.get(key)} field={f} picked={picked === key} onPick={() => pick(key)} /></td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {row && field && <ValuePanel key={picked} theme={theme} view={view} row={row} field={field} editable={editable} onClose={close} />}
    </div>
  );
}
