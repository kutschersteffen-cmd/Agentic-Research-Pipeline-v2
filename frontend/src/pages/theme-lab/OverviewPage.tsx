import type { ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { LoadError } from "../../components/LoadError";
import { ScreenHead } from "../../components/ScreenHead";
import { flaggedFirst } from "../../lib/themeLab";
import { useRadar } from "../../lib/useRadar";
import { companiesHref, go, graphHref, machineHref, searchHref } from "../theme-builder/address";
import { ListWindow, Loading, Section, count } from "../theme-builder/parts";
import { refOf, useThemes, type ThemeState } from "../theme-builder/themeApi";
import { nextHref, resolveTab } from "./tabs";

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dayText = (iso: string) => DAY.format(new Date(iso));

/** A theme's name with its version, where the list holds more than one of it. */
const nameIn = (themes: ThemeState[], t: ThemeState) => (themes.filter((x) => x.taxonomy_id === t.taxonomy_id).length > 1 ? `${t.name}, version ${t.version}` : t.name);

/** What a cell of a list says, and whether it waits for a person. */
type Cell = { text: string; waits?: boolean };

const machineCell = (t: ThemeState): Cell => {
  if (t.status === "approved") return { text: `Approved, version ${t.version}`, waits: t.next_step === "machine" }; // its schema waits for the approval
  if (t.build.state === "running") return { text: "ARP is building it" };
  if (t.status === "in_review") return { text: "In review", waits: true };
  if (t.status === "sent_back") return { text: "Sent back", waits: true };
  if (t.boxes === 0) return { text: "Not started" };
  return t.boxes_open > 0 ? { text: `${t.boxes_open} of ${t.boxes} boxes to check`, waits: true } : { text: "All boxes checked", waits: true };
};

/** The companies of a theme: its index or portfolio, else the companies of its newest run, else the call to choose. */
const companiesCell = (t: ThemeState): Cell => {
  if (t.source_name) return { text: `${(t.source_count ?? 0).toLocaleString("en-US")}, ${t.source_name}` };
  const waits = t.next_step === "companies";
  if (t.run_companies == null) return { text: "Not chosen yet", waits };
  const underway = t.run_status === "pending" || t.run_status === "running";
  return { text: `${t.run_companies.toLocaleString("en-US")} ${t.run_companies === 1 ? "company" : "companies"}, ${underway ? "in this run" : "from an earlier run"}`, waits };
};

const searchCell = (t: ThemeState): Cell => {
  if (t.run_status === "pending" || t.run_status === "running") return { text: "Running" };
  if (t.run_status === "cancelled") return { text: "Stopped", waits: true };
  if (t.run_status === "failed") return { text: "Failed", waits: true };
  if (!t.run_id) return { text: "No run yet", waits: t.next_step === "search" };
  const points = t.ratings.state === "draft" || t.ratings.state === "sent_back" ? t.ratings.unclear + t.ratings.unclear_levels : 0;
  return points > 0 ? { text: count(points, "point", "points") + " to review", waits: true } : { text: "Reviewed" };
};

const deliveryCell = (t: ThemeState): Cell => {
  const { state, sent_at } = t.ratings;
  if (sent_at) return { text: `Sent ${dayText(sent_at)}` };
  if (state === "approved") return { text: t.last_approved ? `Approved ${dayText(t.last_approved.approved_at)}` : "Approved" };
  if (state === "in_review") return { text: "Waits for approval", waits: true };
  if (state === "sent_back") return { text: "Sent back", waits: true };
  return { text: "Not submitted yet", waits: t.next_step === "delivery" };
};

const cellOf = (c: Cell, to: string, label: string): ReactNode => (
  <td data-label={label}><a className={c.waits ? "tb-warn" : undefined} href={to}>{c.text}</a></td>
);

/** The page of all lists: every theme with where it stands on its three pages, and the signals a new theme can start from. */
export function OverviewPage() {
  const themes = useThemes();
  const radar = useRadar();
  const signals = flaggedFirst(radar.data?.themes ?? []);
  return (
    <div className="tb-page">
      <ScreenHead title="Overview" />
      <Section title="Your themes" actions={<a className="button-link" href={graphHref("choose")}><Icon name="Add" />New theme</a>}>
        {themes.isError && <LoadError what="The themes" error={themes.error} />}
        {themes.isPending && <Loading />}
        {themes.data?.length === 0 && <p className="muted">No themes yet. New theme starts the first one.</p>}
        {!!themes.data?.length && (
          <ListWindow rows={themes.data} name={(t) => t.name} find="Find a theme">{(shown) => (
            <table className="tb-table phone-rows" aria-label="Your themes">
              <thead><tr><th>Theme</th><th>1. Theme Machine</th><th>2. Companies</th><th>3. Search & Results</th><th>Delivery</th><th>Next review</th></tr></thead>
              <tbody>
                {shown.map((t) => {
                  const ref = refOf(t);
                  return (
                    <tr key={`${t.taxonomy_id}/${t.version}`} onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) go(nextHref(t)); }}>
                      <td><a href={nextHref(t)}>{nameIn(themes.data, t)}</a></td>
                      {cellOf(machineCell(t), machineHref(ref), "1. Theme Machine")}
                      {cellOf(companiesCell(t), companiesHref(ref), "2. Companies")}
                      {cellOf(searchCell(t), searchHref(ref, t.run_id ? undefined : "search"), "3. Search & Results")}
                      {cellOf(deliveryCell(t), searchHref(ref, resolveTab("delivery", t)), "Delivery")}
                      <td data-label="Next review">{t.open_review?.name ?? "–"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}</ListWindow>
        )}
      </Section>
      <Section title="Emerging radar signals" actions={<a className="button-link secondary" href="#/emergingThemes">Open Theme Radar</a>}>
        {radar.isError && <LoadError what="The radar" error={radar.error} className="tb-failure" />}
        {radar.data && signals.length === 0 && <p className="muted">No signals yet. Start a scan in the Theme Radar.</p>}
        {signals.length > 0 && (
          <ListWindow rows={signals} name={(s) => s.label} find="Find a signal">{(shown) => (
            <table className="tb-table" aria-label="Emerging radar signals">
              <thead><tr><th>Signal</th><th className="tb-w-number">Jump</th><th className="tb-w-action"><span className="visually-hidden">Action</span></th></tr></thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.radar_id}>
                    <td>{s.label}</td>
                    <td className="tb-number">{Number.isFinite(s.burst) ? s.burst.toFixed(1) : "new"}</td>
                    <td><a href={graphHref("choose", { signal: s.radar_id })} aria-label={`Start, new theme from ${s.label}`}>Start</a></td>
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
