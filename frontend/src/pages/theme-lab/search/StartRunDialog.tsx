import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { Switch } from "../../../components/ui/Switch";
import { Modal } from "../../../components/ui/Modal";
import { Failure, count } from "../../theme-builder/parts";
import { AS_THEME_SAYS, LINK_NAMES, LINK_TYPES, clickedLink, leftOutByLinks } from "../../theme-builder/linkTypes";
import type { CompanyRating, RunPlan, ThemeCompanies } from "../../theme-builder/themeApi";
import type { ScopeChange, ScopeNow } from "../useScope";
import type { Coverage } from "../coverage";
import type { ThemeProfile } from "../profile-window/profileApi";
import type { ThemeValues } from "../values/valuesApi";
import { TEXTS, callsText, companiesText, readableOf, valueCallsText } from "./stages";

type Choice = keyof RunPlan["scopes"];
const CHOICES: [Choice, string][] = [["to_read", "New and changed"], ["all", "All companies"], ["failed", "Failed last time"]];
const MODEL_NAMES = { cheap: "Low cost", normal: "Standard", max: "Highest quality" } as const;

type Props = {
  list: ThemeCompanies; scope: ScopeNow; plan: RunPlan; coverage: Coverage[] | undefined; ratings: CompanyRating[] | undefined; disabled: boolean;
  pending: boolean; error: unknown; values: ThemeValues | undefined; profile: ThemeProfile | undefined;
  onChange: (patch: ScopeChange) => void; onStart: (ids: string[], limit: number | null) => void; onApply: () => void; onClose: () => void;
};

/** The first choice that has companies, or "All companies" when the saved setting asks to read them again. */
const firstChoice = (scope: ScopeNow, plan: RunPlan): Choice =>
  scope.read_again ? "all" : CHOICES.find(([id]) => plan.scopes[id].length > 0)?.[0] ?? "to_read";

/** "Start run": what the run reads, who counts as part of the theme, and what it may cost. Nothing is sent before Start. */
export function StartRunDialog({ list, scope, plan, coverage, ratings, disabled, pending, error, values, profile, onChange, onStart, onApply, onClose }: Props) {
  const [choice, setChoice] = useState<Choice>(() => firstChoice(scope, plan));
  const [limit, setLimit] = useState(() => (plan.cost_limit_usd == null ? "" : String(plan.cost_limit_usd)));
  /** the field holds something that is no number ("1e"): the browser then gives an empty value, which must not count as "No limit" */
  const [unreadable, setUnreadable] = useState(false);
  const ids = plan.scopes[choice];
  const typed = limit.trim() === "" ? null : Number(limit);
  const limitOk = typed === null ? !unreadable : (Number.isFinite(typed) && typed > 0);
  const applying = plan.scopes.to_read.length === 0 && list.filters_changed;
  const readable = readableOf(ids, coverage);
  const calls = plan.calls_per_company * readable;
  const cost = plan.cost_per_company_usd == null ? null : plan.cost_per_company_usd * readable;
  const outBy = leftOutByLinks(ratings, scope.links);
  const reading = scope.schema_values && list.value_calls_per_activity > 0; // without an approved schema there is nothing to read
  /** values are read only for companies in the theme: at most as many as have some now, not every company of the run */
  const inTheme = new Set(values?.rows.map((r) => r.company_id)).size;
  const valuesCost = reading && values?.state === "finished" && values.done && values.cost_usd != null ? (values.cost_usd / values.done) * Math.min(readable, inTheme) : null;
  const settings = [
    TEXTS[list.search].title, scope.whole_report ? "the whole report" : `${scope.passages} passages`, `${MODEL_NAMES[scope.models]} models`,
    plan.schema_version == null ? null : `schema version ${plan.schema_version}`,
    reading && profile ? `Extraction Profile ${profile.label}` : null,
  ].filter(Boolean).join(", ");
  return (
    <Modal title="Start run" onClose={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
        {applying
          ? <button type="button" disabled={disabled || pending} aria-busy={pending} onClick={onApply}>Apply filters</button>
          : <button type="button" disabled={disabled || pending || ids.length === 0 || !limitOk} aria-busy={pending} onClick={() => onStart(ids, typed)}>Start</button>}
      </>
    )}>
      <div className="tl-dialog">
        <fieldset className="tl-reads">
          <legend>Reports to read</legend>
          {CHOICES.map(([id, name]) => (
            <label key={id} className="tl-choice">
              <input type="radio" name="reports-to-read" checked={choice === id} onChange={() => setChoice(id)} />
              <span>{name}</span>{" "}<span className="tl-count">{plan.scopes[id].length.toLocaleString("en-US")}</span>
            </label>
          ))}
        </fieldset>
        <fieldset className="tl-links">
          <legend>Who counts as part of the theme?</legend>
          <label className="tl-switch-row">
            <Switch label="Read the type of link" on={scope.link_types} disabled={disabled} onChange={(link_types) => onChange({ link_types })} />
            <span>Read the type of link</span>
          </label>
          {scope.link_types ? (
            <div className="chips tl-marks" role="group" aria-label="Type of link">
              <button type="button" className="secondary" aria-pressed={scope.links == null} disabled={disabled} onClick={() => { const patch = clickedLink(scope.links, "theme"); if (patch) onChange(patch); }}><Icon name="Approve" />{AS_THEME_SAYS}</button>
              {LINK_TYPES.map((t) => (
                <button key={t} type="button" className="secondary" aria-pressed={scope.links?.includes(t) ?? false} disabled={disabled} onClick={() => { const patch = clickedLink(scope.links, t); if (patch) onChange(patch); }}><Icon name="Approve" />{LINK_NAMES[t]}</button>
              ))}
            </div>
          ) : scope.links ? <small className="muted">The next run does not read the type of link, so new companies count as the theme says.</small> : null}
          {scope.link_types && outBy !== "–" && <small className="muted">Leaves out: {outBy}</small>}
        </fieldset>
        {readable < ids.length && <p className="muted">{`${companiesText(ids.length)}, ${readable.toLocaleString("en-US")} with a report to read`}</p>}
        <p className="tl-settings">{settings}</p>
        <p><strong>{callsText(calls)}{reading ? valueCallsText(list.value_calls_per_activity) : ""}</strong></p>
        <p>Expected cost: {cost == null ? "Not known yet. No run like this one has finished." : `about ${(cost + (valuesCost ?? 0)).toFixed(2)} USD${reading && valuesCost == null ? " without the values" : ""}`}</p>
        <label className="tb-field tl-limit">
          <span>Cost limit in USD</span>
          <input type="number" aria-label="Cost limit in USD" inputMode="decimal" min="0" step="any" value={limit} disabled={disabled} aria-invalid={!limitOk} onInput={(e) => setUnreadable(e.currentTarget.validity.badInput)} onChange={(e) => setLimit(e.target.value)} />
          <small className={limitOk ? "muted" : "tl-warn"}>{typed === null && limitOk ? "No limit" : limitOk ? `The run stops when the finished companies cost ${typed} USD.` : "The limit must be above 0."}</small>
        </label>
        {ids.length === 0 && !applying && <small className="muted">{count(0, "company", "companies")} to read in this choice.</small>}
        <Failure of={error} />
      </div>
    </Modal>
  );
}
