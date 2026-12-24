import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { detailOf } from "../../../lib/board";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { Switch } from "../voting/Switch";
import { checkFile, useListChange } from "./api";
import { loadBody } from "./engagementList";
import { useThemeNames } from "./standardsApi";
import { Icon } from "../../../components/Icon";

type FileChange = S["FileChange"];
const FEW = 2; // choices that stand side by side; more go into a list
const DECIDE = ["Themes differ", "Not held", "Unknown theme"]; // a person has to look at these

function Choice({ change: c, value, onChange }: { change: FileChange; value: string; onChange: (choice: string) => void }) {
  const label = `${c.change}: ${c.name}`;
  if (c.choices.length === 1) return <span className="muted">{value}</span>;
  if (c.choices.length > FEW) return <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>{c.choices.map((x) => <option key={x}>{x}</option>)}</select>;
  return <Switch label={label} options={Object.fromEntries(c.choices.map((x) => [x, x]))} value={value} onChange={onChange} />;
}

const searched = ({ change: c }: { change: FileChange }) => [c.name, c.change, c.detail].join(" ");

function Changes({ changes, choices, onChoose }: { changes: FileChange[]; choices: string[]; onChoose: (at: number, choice: string) => void }) {
  const { shown, search } = useListSearch(changes.map((change, at) => ({ change, at })), searched, "Search changes");
  return (
    <>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="What changes">
        <table className="co-table dk-table dk-check">
          <thead><tr><th scope="col">Company</th><th scope="col">Change</th><th scope="col">Detail</th><th scope="col">Choice</th></tr></thead>
          <tbody>
            {shown.map(({ change: c, at }) => (
              <tr key={at}>
                <td>{c.name}</td>
                <td className={DECIDE.includes(c.change) ? "dk-amber" : undefined}>{c.change}</td>
                <td>{c.detail}</td>
                <td><Choice change={c} value={choices[at]} onChange={(choice) => onChoose(at, choice)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function CheckedFile({ year, check, fileName, onSaved, onCancel }: { year: number; check: S["ListCheck"]; fileName: string; onSaved: () => void; onCancel: () => void }) {
  const [choices, setChoices] = useState(check.changes.map((c) => c.default));
  const save = useListChange(year);
  const body = loadBody(check, choices, fileName, useThemeNames());
  const figures = [
    { label: "Rows in the file", value: String(check.rows) }, { label: "Already on the list", value: String(check.on_list) }, { label: "New", value: String(check.new) },
    ...(check.not_held === null ? [] : [{ label: "Not held", value: String(check.not_held) }]), { label: "Would be taken off", value: String(check.taken_off) },
  ];
  return (
    <>
      <KeyFigures figures={figures} />
      <h2>What changes</h2>
      {check.changes.length === 0
        ? <p className="muted">Nothing needs a choice.</p>
        : <Changes changes={check.changes} choices={choices} onChoose={(at, choice) => setChoices(choices.map((c, i) => (i === at ? choice : c)))} />}
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      <div className="dk-actions">
        <button type="button" className="btn-primary" disabled={save.isPending || body.entries.length + body.removed.length === 0} aria-busy={save.isPending} onClick={() => save.mutate({ kind: "load", body }, { onSuccess: onSaved })}><Icon name="Save" />Save list</button>
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </div>
    </>
  );
}

/** `Load list`: the file is compared with the list first; nothing is stored before `Save list`. */
export function LoadList({ year, onSaved, onCancel }: { year: number; onSaved: () => void; onCancel: () => void }) {
  const check = useMutation({ mutationFn: (file: File) => checkFile(year, file) });
  if (check.data) return <CheckedFile year={year} check={check.data} fileName={check.variables.name} onSaved={onSaved} onCancel={onCancel} />;
  return (
    <>
      <label className="field-label">File for {year}
        <input type="file" accept=".xlsx,.csv" disabled={check.isPending} onChange={(e) => { const file = e.target.files?.[0]; if (file) check.mutate(file); }} />
      </label>
      <p className="muted">Excel or csv. Columns: ISIN, LEI, Company, Themes (several separated by a semicolon), Individual theme, Lead.</p>
      {check.isPending && <p className="muted loading" role="status">Checking the file…</p>}
      {check.isError && <p className="error-text" role="alert">{detailOf(check.error)}</p>}
    </>
  );
}
