import "../themeLab.css";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { PAGES } from "../../theme-builder/address";
import { Failure, Loading, StepPage, usePick, useRights } from "../../theme-builder/parts";
import { refOf, type ThemeState } from "../../theme-builder/themeApi";
import type { TabProps } from "../tabs";
import { valueText } from "./kinds";
import { correctedTo } from "./valuesLogic";
import { NotRead } from "./NotRead";
import { ValuePanel } from "./ValuePanel";
import { downloadValues, useValues, type ValueField, type ValueRow, type ThemeValues } from "./valuesApi";

const OTHER = "other";

/** The values of the schema for every company, one activity at a time. */
export function ValuesTab({ theme }: TabProps) {
  const values = useValues(refOf(theme));
  return (
    <StepPage title={PAGES[2][1]} theme={theme} question="What do the reports say about each company?">
      <Failure of={values.error} />
      {values.isPending && <Loading />}
      {values.data && (values.data.state === "off" && values.data.rows.length === 0
        ? <NotRead theme={theme} released={values.data.schema_version !== null} />
        : <Values theme={theme} view={values.data} />)}
    </StepPage>
  );
}

const activitiesOf = (fields: ValueField[]) => {
  const list = [...new Map(fields.filter((f) => f.activity_id).map((f) => [f.activity_id!, f.activity ?? f.activity_id!])).entries()].map(([id, name]) => ({ id, name }));
  return fields.some((f) => !f.activity_id) ? [...list, { id: OTHER, name: "Other values" }] : list;
};

/** What a cell says: the value with its unit, or why there is none. */
function Cell({ row, picked, onPick }: { row: ValueRow | undefined; picked: boolean; onPick: () => void }) {
  if (!row) return <span className="muted">Not read yet</span>;
  const open = row.status === "doubtful" && !row.decision;
  const text = correctedTo(row) ?? valueText(row);
  return (
    <button type="button" className="tl-cell" aria-pressed={picked} onClick={onPick}>
      {open && <span className="tl-dot" role="img" aria-label="Waits for a decision" />}
      {text ? <span>{text}</span> : <span className="muted">{row.status === "error" ? "Not read" : "Not stated"}</span>}
      {row.decision?.state === "corrected" && <small>Corrected</small>}
    </button>
  );
}

function Values({ theme, view }: { theme: ThemeState; view: ThemeValues }) {
  const { canEdit } = useRights();
  const editable = canEdit && (theme.ratings.state === "draft" || theme.ratings.state === "sent_back");
  const activities = activitiesOf(view.fields);
  const [chosen, setChosen] = useState<string>();
  const activity = activities.find((a) => a.id === chosen) ?? activities[0];
  const fields = view.fields.filter((f) => (activity?.id === OTHER ? !f.activity_id : f.activity_id === activity?.id));
  const byPair = new Map(view.rows.map((r) => [`${r.company_id}|${r.field_id}`, r]));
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
            <thead><tr><th scope="col">Company</th>{fields.map((f) => <th key={f.field_id} scope="col">{f.name}{f.unit && <small>{f.unit}</small>}</th>)}</tr></thead>
            <tbody>
              {companies.map(([id, name]) => (
                <tr key={id}>
                  <th scope="row">{name}</th>
                  {fields.map((f) => {
                    const r = byPair.get(`${id}|${f.field_id}`);
                    const key = `${id}|${f.field_id}`;
                    return <td key={f.field_id} data-label={f.name} onClick={(e) => { if (r && e.target === e.currentTarget) pick(key); }}><Cell row={r} picked={picked === key} onPick={() => pick(key)} /></td>;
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
