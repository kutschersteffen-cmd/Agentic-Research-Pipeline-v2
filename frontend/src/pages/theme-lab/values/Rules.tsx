import { useState } from "react";
import { Failure } from "../../theme-builder/parts";
import { refOf, useThemeAction, type ThemeState } from "../../theme-builder/themeApi";
import { KINDS } from "./kinds";
import { setLimits, type Classification } from "./valuesApi";

type Limits = Classification["limits"];

/** A number that saves as soon as it is a valid one. */
function LimitField({ label, value, min, max, onSave }: { label: string; value: number; min: number; max: number; onSave: (v: number) => void }) {
  const [typed, setTyped] = useState(String(value));
  const [seen, setSeen] = useState(value);
  if (seen !== value) { setSeen(value); setTyped(String(value)); }
  return (
    <label className="tl-limit"><span className="tl-sr">{label}</span>
      <input type="number" inputMode="decimal" min={min} max={max} step="any" value={typed} aria-label={label}
        onChange={(e) => { setTyped(e.target.value); const v = Number(e.target.value); if (e.target.value.trim() !== "" && Number.isFinite(v) && v >= min && v <= max && v !== value) onSave(v); }} /> %
    </label>
  );
}

/** The rules in the order they are tried, and the two limits. */
export function Rules({ theme, limits, editable }: { theme: ThemeState; limits: Limits; editable: boolean }) {
  const save = useThemeAction((next: Limits) => setLimits(refOf(theme), next));
  const limit = (key: keyof Limits, label: string, min: number, max: number) =>
    editable ? <LimitField label={label} value={limits[key]} min={min} max={max} onSave={(v) => save.mutate({ ...limits, [key]: v })} /> : <>{limits[key]} %</>;
  return (
    <>
      <div className="tb-table-wrap tl-frame">
        <table className="tb-table tl-blocks">
          <thead><tr><th scope="col">Kind</th><th scope="col">Rule, the first that fits counts</th><th scope="col">Limit</th></tr></thead>
          <tbody>
            {KINDS.map((k) => (
              <tr key={k.id}>
                <th scope="row">{k.name}</th>
                <td data-label="Rule">{k.rule}</td>
                <td data-label="Limit">{k.id === "pure_play" ? limit("pure_play", "Limit for Pure play: share of revenue", 1, 100) : k.id === "growing" ? limit("growing", "Limit for Growing: change", 1, 500) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Failure of={save.error} />
      <p className="muted">The limits are a proposal. Only 50 % is agreed.{!editable && " The list is submitted, so the limits cannot change."}</p>
    </>
  );
}
