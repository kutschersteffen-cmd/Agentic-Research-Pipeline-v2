import { useNavigate } from "react-router-dom";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { factName } from "../proxybeacon/reviews";
import { useEngagementList } from "./api";
import { DeskForm, Field } from "./DeskForm";
import { useEngagements } from "./engagementApi";
import { millions, yearOf, type Listed, type ThemeId } from "./engagementList";
import { engagementPath, goalText } from "./engagements";
import { guidelinePath, KIND, PILLARS, rowsOf, THEMES_PAGE, type Row, type Theme } from "./standards";
import { standards, useGuidelines, useStandardsChange } from "./standardsApi";
import { useFields } from "./useFields";

const themePath = (id: string, view = ""): string => `${THEMES_PAGE}/${id}${view}`;
const inReports = (theme: Theme): string => (theme.pillar ? PILLARS[theme.pillar] : "Chosen per company");

function useRows(): Row[] {
  const guidelines = useGuidelines().data;
  return guidelines ? rowsOf(guidelines, factName) : [];
}

export function ThemeList({ themes }: { themes: Theme[] }) {
  const navigate = useNavigate();
  const rows = useRows();
  const count = (theme: Theme, kind: Row["kind"]) => rows.filter((r) => r.theme === theme.id && r.kind === kind).length || "–";
  return (
    <>
      <p className="muted">Themes are the reasons why a company is on the engagement list.</p>
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Themes">
        <table className="co-table dk-table">
          <thead><tr><th scope="col">Theme</th><th scope="col">What it covers</th><th scope="col">In reports as</th><th scope="col" className="r dk-wide">Voting guidelines</th><th scope="col" className="r dk-wide">Expectations</th><th scope="col" className="r dk-wide">Companies on the list</th></tr></thead>
          <tbody>
            {themes.map((t) => (
              <tr key={t.id} onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) void navigate(themePath(t.id).slice(1)); }}>
                <td><a href={themePath(t.id)}>{t.name}</a></td><td className="dk-of">{t.covers}</td><td>{inReports(t)}</td>
                <td className="r dk-wide">{count(t, "voting")}</td><td className="r dk-wide">{count(t, "expectation")}</td><td className="r dk-wide">{t.companies}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">A company can have several themes, so the numbers add up to more than the companies on the list.</p>
    </>
  );
}

function GuidelinesOf({ rows }: { rows: Row[] }) {
  const { shown, search } = useListSearch(rows, (r) => [r.text, r.checkedWith].join(" "), "Search guidelines");
  if (rows.length === 0) return <p className="muted">None yet.</p>;
  return (
    <>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label={`${KIND[rows[0].kind]}s`}>
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Guideline</th><th scope="col">Checked with</th><th scope="col" className="r">Not met</th></tr></thead>
          <tbody>{shown.map((r) => <tr key={r.id}><td><a href={guidelinePath(r.id)}>{r.text}</a></td><td className="dk-check-with">{r.checkedWith ?? <span className="muted">Not linked yet</span>}</td><td className="r dk-count">{r.notMet}</td></tr>)}</tbody>
        </table>
      </div>
    </>
  );
}

function CompaniesOf({ companies, theme }: { companies: Listed[]; theme: Theme }) {
  const engagements = (useEngagements("open").data ?? []).filter((e) => e.theme_id === theme.id);
  const { shown, search } = useListSearch(companies, (c) => c.name, "Search companies");
  const seesHoldings = companies.some((c) => c.held_eur !== null);
  if (companies.length === 0) return <p className="muted">None yet.</p>;
  return (
    <>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Companies on the engagement list">
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Company</th><th scope="col">Objective</th>{seesHoldings && <th scope="col" className="r">Held, €m</th>}</tr></thead>
          <tbody>
            {shown.map((c) => {
              const engagement = engagements.find((e) => e.company_uuid === c.company_uuid);
              return (
                <tr key={c.company_uuid}>
                  <td><a href={`#/companies/${c.company_uuid}/stewardship`}>{c.name}</a></td>
                  <td className="dk-of">{engagement ? <a href={engagementPath(engagement.engagement_id)}>{goalText(engagement)}</a> : <span className="muted">None yet</span>}</td>
                  {seesHoldings && <td className="r dk-held">{millions(c.held_eur ?? 0)}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** Everything on one theme: how we vote, what we expect, and the companies chosen for it this year. */
export function ThemePage({ theme }: { theme: Theme }) {
  const mayChange = useMe()?.role !== "viewer";
  const rows = useRows().filter((r) => r.theme === theme.id);
  const listed = useEngagementList(yearOf(null)).data?.companies ?? [];
  const companies = listed.filter((c) => c.themes.includes(theme.id)).sort((a, b) => (b.held_eur ?? 0) - (a.held_eur ?? 0));
  return (
    <div className="dk-engagement dk-theme">
      <div className="dk-head">
        <div>
          <p className="dk-back"><a href={THEMES_PAGE}>Themes</a></p>
          <h2 className="dk-goal">{theme.name}</h2>
          <p className="muted">{theme.covers}. In reports as: {inReports(theme)}.</p>
        </div>
        {mayChange && <a className="wg-button" href={themePath(theme.id, "/edit")}>Edit theme</a>}
      </div>
      {(["voting", "expectation"] as const).map((kind) => <section key={kind}><h2>{KIND[kind]}s</h2><GuidelinesOf rows={rows.filter((r) => r.kind === kind)} /></section>)}
      <section><h2>Companies on the engagement list, {companies.length}</h2><CompaniesOf companies={companies} theme={theme} /></section>
    </div>
  );
}

export function EditTheme({ theme, version }: { theme: Theme; version: number }) {
  const navigate = useNavigate();
  const { form, bind } = useFields({ name: theme.name, covers: theme.covers, pillar: theme.pillar ?? "" });
  const save = useStandardsChange();
  const back = () => void navigate(themePath(theme.id).slice(1));
  const body = { name: form.name, covers: form.covers, pillar: (form.pillar || null) as S["EditTheme"]["pillar"], version };
  return (
    <DeskForm list={THEMES_PAGE} title="Edit theme" save="Save" pending={save.isPending} error={save.error} onCancel={back} onSave={() => save.mutate(() => standards.theme(theme.id as ThemeId, body), { onSuccess: back })}>
      <Field label="Theme" note="The new name appears everywhere, also on the engagement lists of earlier years."><input required {...bind("name")} /></Field>
      <Field label="What it covers"><input required {...bind("covers")} /></Field>
      <Field label="In reports as"><select {...bind("pillar")}><option value="">Chosen per company</option>{Object.entries(PILLARS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></Field>
    </DeskForm>
  );
}
