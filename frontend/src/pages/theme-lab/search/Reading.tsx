import { Switch } from "../../../components/ui/Switch";
import type { RunSummary, ThemeCompanies } from "../../theme-builder/themeApi";
import type { ScopeChange, ScopeNow } from "../useScope";
import type { ThemeProfile } from "../profile-window/profileApi";
import type { ThemeValues } from "../values/valuesApi";
import { callsText, valueCallsText, valuesPerActivity } from "./stages";

const PASSAGES = [6, 10, 12, 20, 24] as const;
const MODELS = [["cheap", "Low cost"], ["normal", "Standard"], ["max", "Highest quality"]] as const;

type Props = { list: ThemeCompanies; scope: ScopeNow; disabled: boolean; calls: number | null; lastRun: RunSummary | undefined; values: ThemeValues | undefined; profile: ThemeProfile | undefined; onChange: (patch: ScopeChange) => void; onSchema: () => void; onProfile: () => void };

function Row({ name, note, children }: { name: string; note?: string; children: React.ReactNode }) {
  return (
    <div className="tl-way">
      <div className="tl-way-head"><strong>{name}</strong></div>
      {note && <small className="muted">{note}</small>}
      {children}
    </div>
  );
}

/** Stage 4 of the chosen search: how much of a report the model reads, with which models, and what the run may cost. */
export function Reading({ list, scope, disabled, calls, lastRun, values, profile, onChange, onSchema, onProfile }: Props) {
  const revenue = scope.reported_revenue ?? list.reported_revenue_default;
  const names = list.models?.[scope.models];
  const whole = scope.whole_report;
  const released = values?.schema_version != null;
  const reading = scope.schema_values && (released || values === undefined); // while the values are loading, the switch stays as it was saved
  return (
    <div className="tl-ways">
      <Row name="Read per report">
        <div className="chips" role="group" aria-label="Read per report">
          {PASSAGES.map((n) => <button key={n} type="button" className="secondary" aria-pressed={!whole && scope.passages === n} disabled={disabled} onClick={() => (whole || scope.passages !== n) && onChange({ passages: n, whole_report: false })}>{`${n} passages`}</button>)}
          <button type="button" className="secondary" aria-pressed={whole} disabled={disabled} onClick={() => !whole && onChange({ whole_report: true })}>The whole report</button>
        </div>
        {whole && <small className="muted">A whole report can cost many times more than 12 passages.</small>}
      </Row>
      <Row name="Models" note="For finding companies.">
        <div className="seg" role="group" aria-label="Models">
          {MODELS.map(([value, name]) => <button key={value} type="button" aria-pressed={scope.models === value} disabled={disabled} onClick={() => scope.models !== value && onChange({ models: value })}>{name}</button>)}
        </div>
        {names && (
          <small className="muted">
            {names.reads} reads{scope.company_reading ? <><br />{names.checks} checks revenue share, risks and opportunities</> : null}
          </small>
        )}
      </Row>
      <Row name="Small models sort out first" note="Two small models check the passages and leave out companies whose passages do not state the business.">
        <Switch label="Small models sort out first" on={scope.small_models === true} disabled={disabled} onChange={(small_models) => onChange({ small_models })} />
        {scope.small_models === true && !list.small_models_tuned && <small className="tl-warn" role="note">Not tested for this theme yet. It can leave out companies that fit.</small>}
      </Row>
      <Row name="Reported revenue decides">
        <Switch label="Reported revenue decides" on={revenue} disabled={disabled} onChange={(next) => onChange({ reported_revenue: next === list.reported_revenue_default ? null : next })} />
      </Row>
      <Row name="Read revenue share, risks and opportunities" note="For each company in the theme.">
        <Switch label="Read revenue share, risks and opportunities" on={scope.company_reading} disabled={disabled} onChange={(company_reading) => onChange({ company_reading })} />
      </Row>
      <Row name="Read the values of the schema" note={values === undefined ? undefined : released ? `${valuesPerActivity(values.fields)} values for each activity a company is in. Schema version ${values.schema_version}.` : "The schema is not approved yet."}>
        <Switch label="Read the values of the schema" on={reading} disabled={disabled || !released} onChange={(schema_values) => onChange({ schema_values })} />
        {released && <button type="button" className="secondary" onClick={onSchema}>Change</button>}
        {released && profile && <p className="tl-line">Extraction Profile: {profile.label} <button type="button" className="secondary" aria-label="Change the Extraction Profile" onClick={onProfile}>Change</button></p>}
      </Row>
      <p className="tl-line">
        {calls !== null ? `${callsText(calls)}${reading ? valueCallsText(list.value_calls_per_activity) : ""}.` : "Counting the model calls …"}
        {lastRun && lastRun.search === list.search && lastRun.read > 0 ? ` Last run: the model read ${lastRun.read.toLocaleString("en-US")} ${lastRun.read === 1 ? "report" : "reports"}.` : ""}
      </p>
    </div>
  );
}
