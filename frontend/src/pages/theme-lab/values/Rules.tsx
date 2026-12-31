import { useRef, useState } from "react";
import { useStableCallback } from "../../../lib/useStableCallback";
import { Failure } from "../../theme-builder/parts";
import { refOf, useThemeAction, type ThemeState } from "../../theme-builder/themeApi";
import { KINDS } from "./kinds";
import { setLimits, type Classification } from "./valuesApi";

type Limits = Classification["limits"];

const PAUSE_MS = 500;

/** A number that saves by itself: after a short pause, since "70" is typed as "7" first, or when the field is left. What the server says does not replace what is being typed. */
function LimitField({ label, value, min, max, onSave }: { label: string; value: number; min: number; max: number; onSave: (v: number) => void }) {
  const [typed, setTyped] = useState(String(value));
  const [seen, setSeen] = useState(value);
  const [focused, setFocused] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  if (seen !== value) { setSeen(value); if (!focused) setTyped(String(value)); }
  const valid = (text: string) => text.trim() !== "" && Number(text) >= min && Number(text) <= max;
  const send = useStableCallback((text: string) => { clearTimeout(timer.current); if (valid(text) && Number(text) !== value) onSave(Number(text)); });
  return (
    <label className="tl-limit"><span className="tl-sr">{label}</span>
      <input type="number" inputMode="decimal" min={min} max={max} step="any" value={typed} aria-label={label} aria-invalid={!valid(typed)}
        onFocus={() => setFocused(true)} onBlur={() => { setFocused(false); if (valid(typed)) send(typed); else setTyped(String(value)); }}
        onChange={(e) => { const text = e.target.value; setTyped(text); clearTimeout(timer.current); timer.current = setTimeout(() => send(text), PAUSE_MS); }} /> %
    </label>
  );
}

/** The rules in the order they are tried, and the two limits. */
export function Rules({ theme, limits, editable }: { theme: ThemeState; limits: Limits; editable: boolean }) {
  const save = useThemeAction((next: Limits) => setLimits(refOf(theme), next));
  const now = save.isPending ? save.variables : limits; // the other limit may have been saved a moment ago and not be read again yet
  const limit = (key: keyof Limits, label: string, min: number, max: number) =>
    editable ? <LimitField label={label} value={limits[key]} min={min} max={max} onSave={(v) => save.mutate({ ...now, [key]: v })} /> : <>{limits[key]} %</>;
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
