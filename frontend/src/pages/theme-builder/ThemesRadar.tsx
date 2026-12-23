import { errorDetail } from "../../lib/themeLayers";
import { flaggedFirst } from "../../lib/themeLab";
import { useRadar } from "../../lib/useRadar";
import { ScreenHead } from "../../components/ScreenHead";
import { graphHref, overviewHref, stepHref } from "./address";
import { Failure, ListWindow, Loading, Section, StatusPill } from "./parts";
import { refOf, useThemes, type ThemeState } from "./themeApi";

/** A theme's name with its version, where the list holds more than one of it. */
const nameIn = (themes: ThemeState[], t: ThemeState) => (themes.filter((x) => x.taxonomy_id === t.taxonomy_id).length > 1 ? `${t.name}, version ${t.version}` : t.name);

/** Themes & Radar: every theme with its next step, and the signals a new theme can start from. */
export function ThemesRadar() {
  const themes = useThemes();
  const radar = useRadar();
  const signals = flaggedFirst(radar.data?.themes ?? []);
  return (
    <div className="tb-page">
      <ScreenHead
        title="Themes & Radar"
        lead="A theme's name opens its overview. The next step takes you on with the work."
        aside={<a className="button-link" href={graphHref("choose")}>New theme</a>}
      />
      <Section title="Themes">
        <Failure of={themes.error} />
        {themes.isPending && <Loading />}
        {themes.data?.length === 0 && <p className="muted">No themes yet. New theme starts the first one.</p>}
        {!!themes.data?.length && (
          <ListWindow rows={themes.data} name={(t) => t.name} find="Find a theme">{(shown) => (
            <table className="tb-table" aria-label="Themes">
              <thead><tr><th>Theme</th><th className="tb-w-status">Status</th><th className="tb-w-next">Next step</th></tr></thead>
              <tbody>
                {shown.map((t) => (
                  <tr key={`${t.taxonomy_id}/${t.version}`}>
                    <td><a href={overviewHref(refOf(t))}>{nameIn(themes.data, t)}</a></td>
                    <td><StatusPill theme={t} /></td>
                    <td><a className={t.new_filings ? "tb-warn" : undefined} href={stepHref(t.next_step, refOf(t))}>{t.next_text}</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</ListWindow>
        )}
      </Section>
      <Section title="Emerging radar signals" actions={<a className="button-link secondary" href="#/emergingThemes">Schedules &amp; Signal Health</a>}>
        {radar.isError && <p className="tb-failure" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>}
        {radar.data && signals.length === 0 && <p className="muted">No signals yet. Start a radar scan under Schedules &amp; Signal Health.</p>}
        {signals.length > 0 && (
          <ListWindow rows={signals} name={(s) => s.label} find="Find a signal">{(shown) => (
            <table className="tb-table" aria-label="Emerging radar signals">
              <thead><tr><th>Signal</th><th className="tb-w-number">Burst</th><th className="tb-w-action"><span className="visually-hidden">Action</span></th></tr></thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.radar_id}>
                    <td>{s.label}</td>
                    <td className="tb-number">{Number.isFinite(s.burst) ? `+${s.burst.toFixed(1)}σ` : "new"}</td>
                    <td><a className="button-link secondary" href={graphHref("choose", { signal: s.radar_id })} aria-label={`New theme from ${s.label}`}>New theme</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</ListWindow>
        )}
      </Section>
    </div>
  );
}
