import type { ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { count } from "./parts";
import { toggledValues, valuesOn, withSaved, type Patch } from "./settingsLogic";
import type { ThemeCompanies } from "./themeApi";
import type { ScopeNow } from "../theme-lab/useScope";

type Source = { source_id: string; name: string; company_count?: number | null };
type Props = {
  list: ThemeCompanies; scope: ScopeNow; sources: Source[]; disabled: boolean;
  onChange: (patch: Patch & { without_report?: "keep" | "leave_out" }) => void;
};

/** One button of a row of values: pressed means the value is on; the check mark tells it without colour. It keeps its place when off, so the buttons after it do not move. */
function Toggle({ on, disabled, onClick, children }: { on: boolean; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return <button type="button" className="secondary" aria-pressed={on} disabled={disabled} onClick={onClick}><Icon name="Approve" />{children}</button>;
}

function Choice<T extends string | number>({ label, value, options, disabled, onChange }: { label: string; value: T; options: [T, string][]; disabled: boolean; onChange: (next: T) => void }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, text]) => <button key={String(v)} type="button" aria-pressed={v === value} disabled={disabled} onClick={() => v !== value && onChange(v)}>{text}</button>)}
    </div>
  );
}

function Values({ label, all, saved, disabled, onChange }: { label: string; all: string[]; saved: string[]; disabled: boolean; onChange: (next: string[]) => void }) {
  const shown = withSaved(all, saved);
  const on = valuesOn(shown, saved);
  return (
    <div className="chips" role="group" aria-label={label}>
      {shown.map((v) => <Toggle key={v} on={on.includes(v)} disabled={disabled} onClick={() => { const next = toggledValues(shown, saved, v); if (next) onChange(next); }}>{v}</Toggle>)}
    </div>
  );
}

/** The choices that say who can be checked: the index, region, sector and companies without a report. A change is saved at once. */
export function SettingsTable({ list, scope, sources, disabled, onChange }: Props) {
  const left = (by: string) => list.left_out.filter((c) => (c.by as string) === by).length;
  const row = (name: string, choice: ReactNode, out: ReactNode = "–") => <tr><th scope="row">{name}</th><td>{choice}</td><td className="tb-number">{out}</td></tr>;
  return (
    <table className="tb-table tb-settings phone-rows" aria-label="Settings">
      <thead><tr><th>Setting</th><th>Your choice</th><th className="tb-w-number">Leaves out</th></tr></thead>
      <tbody>
        {row("Index or portfolio", (
          <select aria-label="Index or portfolio" value={scope.source_id ?? ""} disabled={disabled} onChange={(e) => { onChange({ source_id: e.target.value || null, regions: [], sectors: [], industry_codes: [], without_code: true, check_anyway: [] }); }}>
            <option value="">Choose one</option>
            {sources.map((s) => <option key={s.source_id} value={s.source_id}>{s.name}{s.company_count != null ? ` (${count(s.company_count, "company", "companies")})` : ""}</option>)}
          </select>
        ))}
        {row("Region", <Values label="Region" all={list.regions} saved={scope.regions} disabled={disabled || !scope.source_id} onChange={(regions) => onChange({ regions })} />, left("region"))}
        {row("Sector", <Values label="Sector" all={list.sectors} saved={scope.sectors} disabled={disabled || !scope.source_id} onChange={(sectors) => onChange({ sectors })} />, left("sector"))}
        {row("Companies without a report", (
          <Choice label="Companies without a report" value={scope.without_report ?? "keep"} options={[["keep", "Keep them"], ["leave_out", "Leave them out"]]} disabled={disabled || !scope.source_id}
            onChange={(without_report) => onChange({ without_report })} />
        ), scope.without_report === "leave_out" ? left("no_report") : 0)}
      </tbody>
    </table>
  );
}
