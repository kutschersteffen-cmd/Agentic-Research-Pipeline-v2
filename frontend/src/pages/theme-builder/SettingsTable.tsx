import { useState, type ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { Switch } from "../../components/ui/Switch";
import { count } from "./parts";
import { codesShown, shortTitle, toggledCode, toggledValues, valuesOn, withSaved, type Patch } from "./settingsLogic";
import { AS_THEME_SAYS, LINK_NAMES, LINK_TYPES, clickedLink, leftOutByLinks } from "./linkTypes";
import type { CompanyRating, ThemeCompanies } from "./themeApi";
import type { ScopeNow } from "../theme-lab/useScope";

type Source = { source_id: string; name: string; company_count?: number | null };
type Props = {
  /** The page shows one part of the settings: who can be checked (Companies), or how ARP searches, reads and rates them (Search). */
  part: "companies" | "search";
  list: ThemeCompanies; scope: ScopeNow; sources: Source[]; disabled: boolean;
  /** The ratings of the last run that no search word led to; null while nothing was rated. */
  noSearchWord: number | null;
  /** The ratings of the last run, for what a choice of links would leave out. */
  ratings?: CompanyRating[];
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

/** The choices of a run in two groups: who can be checked, and how ARP reads and rates them. A change is saved at once. */
export function SettingsTable({ part, list, scope, sources, disabled, noSearchWord, ratings, onChange }: Props) {
  const left = (by: string) => list.left_out.filter((c) => (c.by as string) === by).length;
  const codes = codesShown(list.industry_codes, scope.industry_codes);
  // "Must match" with every code on saves nothing, so the page keeps the choice until it is reloaded.
  const [matching, setMatching] = useState(false);
  const filtered = matching || scope.industry_codes.length > 0 || !scope.without_code;
  const onCodes = valuesOn(codes.map((c) => c.code), scope.industry_codes);
  const revenue = scope.reported_revenue ?? list.reported_revenue_default;
  const group = (title: string) => <tr className="tb-group"><th scope="colgroup" colSpan={3}>{title}</th></tr>;
  const row = (name: string, choice: ReactNode, out: ReactNode = "–") => <tr><th scope="row">{name}</th><td>{choice}</td><td className="tb-number">{out}</td></tr>;
  return (
    <table className="tb-table tb-settings phone-rows" aria-label="Settings">
      <thead><tr><th>Setting</th><th>Your choice</th><th className="tb-w-number">Leaves out</th></tr></thead>
      <tbody>
        {part === "companies" && <>
        {row("Index or portfolio", (
          <select aria-label="Index or portfolio" value={scope.source_id ?? ""} disabled={disabled} onChange={(e) => { setMatching(false); onChange({ source_id: e.target.value || null, regions: [], sectors: [], industry_codes: [], without_code: true, check_anyway: [] }); }}>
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
        </>}
        {part === "search" && <>
        {group("1. Who can be checked")}
        {row("Industry code", (
          <>
            <Choice label="Industry code" value={filtered ? "match" : "off"} options={[["off", "Off"], ["match", "Must match"]]} disabled={disabled || !scope.source_id}
              onChange={(v) => { setMatching(v === "match"); if (v === "off") onChange({ industry_codes: [], without_code: true }); }} />
            {filtered && (
              <div className="chips" role="group" aria-label="Codes">
                {codes.map((c) => (
                  <Toggle key={c.code} on={onCodes.includes(c.code)} disabled={disabled} onClick={() => { const patch = toggledCode(codes, scope, c.code); if (patch) onChange(patch); }}>
                    {`${c.code} ${shortTitle(c.title)} ${c.count}`.replace("  ", " ")}
                  </Toggle>
                ))}
                <Toggle on={scope.without_code} disabled={disabled} onClick={() => { const patch = toggledCode(codes, scope, null); if (patch) onChange(patch); }}>{`No code ${list.no_code}`}</Toggle>
              </div>
            )}
          </>
        ), left("industry_code"))}
        {group("2. How ARP reads and rates them")}
        {row("Type of link", (
          <>
            <small className="muted">Which links count as being in the theme</small>
            <div className="chips" role="group" aria-label="Type of link">
              <Toggle on={scope.links == null} disabled={disabled} onClick={() => { const patch = clickedLink(scope.links, "theme"); if (patch) onChange(patch); }}>{AS_THEME_SAYS}</Toggle>
              {LINK_TYPES.map((t) => <Toggle key={t} on={scope.links?.includes(t) ?? false} disabled={disabled} onClick={() => { const patch = clickedLink(scope.links, t); if (patch) onChange(patch); }}>{LINK_NAMES[t]}</Toggle>)}
            </div>
          </>
        ), leftOutByLinks(ratings, scope.links))}
        {row("Read the type of link", (
          <div className="tb-switch-hint">
            <Switch label="Read the type of link" on={scope.link_types} disabled={disabled} onChange={(link_types) => onChange({ link_types })} />
            <small className="muted">One more model call per company</small>
          </div>
        ))}
        {row("Search words", <Choice label="Search words" value={scope.search_words ? "match" : "off"} options={[["off", "Off"], ["match", "Must match"]]} disabled={disabled} onChange={(v) => onChange({ search_words: v === "match" })} />,
          !scope.search_words ? "–" : noSearchWord === null ? "Known after a run" : `${noSearchWord} in the last run`)}
        {row("Passages per activity", <Choice label="Passages per activity" value={scope.passages} options={[[6, "6"], [12, "12"], [24, "24"]]} disabled={disabled} onChange={(passages) => onChange({ passages })} />)}
        {row("Reported revenue decides", <Switch label="Reported revenue decides" on={revenue} disabled={disabled} onChange={(next) => onChange({ reported_revenue: next === list.reported_revenue_default ? null : next })} />)}
        {row("Revenue share, risks and opportunities", <Switch label="Revenue share, risks and opportunities" on={scope.company_reading} disabled={disabled} onChange={(company_reading) => onChange({ company_reading })} />)}
        {row("Companies with a result", <Choice label="Companies with a result" value={scope.read_again ? "again" : "keep"} options={[["keep", "Keep the result"], ["again", "Read again"]]} disabled={disabled} onChange={(v) => onChange({ read_again: v === "again" })} />)}
        </>}
      </tbody>
    </table>
  );
}
