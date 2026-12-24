import { useState, type ReactNode } from "react";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { Switch } from "../voting/Switch";
import { logPath } from "./contacts";
import { DeskSearch } from "./DeskSearch";
import { Frame, Waiting } from "./DeskPage";
import { themeName } from "./engagementList";
import { engagementPath, eventText } from "./engagements";
import { useThemeNames } from "./standardsApi";
import { actPath, CATEGORIES, COUNTED, daysText, EMPTY, lineKey, SECTIONS, within, type Category, type Line } from "./today";
import { useDismiss, useLoadCalendar, useToday, type Scope } from "./todayApi";

type Ahead = "30" | "60" | "90";

/** The six categories in the order of the page; what waits for an approval stands below them. */
function Categories({ lines, picked, onPick }: { lines: Line[]; picked: Category | null; onPick: (category: Category | null) => void }) {
  return (
    <div className="dk-cats" role="group" aria-label="Category">
      {COUNTED.map((id) => {
        const n = lines.filter((l) => l.category === id).length;
        return <button key={id} type="button" aria-pressed={id === picked} data-late={(id === "missed" && n > 0) || undefined} onClick={() => onPick(id === picked ? null : id)}><b>{n}</b>{CATEGORIES[id]}</button>;
      })}
    </div>
  );
}

function Rows({ category, lines, mayChange }: { category: Category; lines: Line[]; mayChange: boolean }) {
  const { shown, search } = useListSearch(lines, (l) => `${l.company} ${l.text}`, `Search ${CATEGORIES[category].toLowerCase()}`);
  const dismiss = useDismiss();
  return (
    <>
      {search}
      <div className={lines.length > 10 ? "scroll-box" : undefined}>
        <table className="co-table dk-table dk-plain dk-today">
          <thead><tr><th scope="col" className="dk-company">Company</th><th scope="col">What</th><th scope="col" className="dk-day">When</th><th aria-label="Action" className="dk-act" /></tr></thead>
          <tbody>
            {shown.map((l) => (
              <tr key={lineKey(l)}>
                <td className="dk-company">{l.engagement_id ? <a href={engagementPath(l.engagement_id)}>{l.company}</a> : l.company}</td>
                <td>{l.text}{l.note && <small>{eventText(l.note)}</small>}</td>
                <td className="dk-day">{l.due && <span className={category === "missed" ? "dk-amber" : undefined}>{dayMonth(l.due)}</span>}{l.days !== null && <small>{daysText(l)}</small>}</td>
                <td className="dk-act">
                  <a className="wg-button" href={actPath(l)}>{l.action}</a>
                  {mayChange && l.kind === "unlogged" && l.event_id && <button type="button" className="link-button" disabled={dismiss.isPending} onClick={() => dismiss.mutate(l.event_id!)}>Not needed</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {dismiss.isError && <p className="error-text" role="alert">{detailOf(dismiss.error)}</p>}
    </>
  );
}

function CalendarFile({ loaded }: { loaded: S["LoadedCalendar"] | null }) {
  const load = useLoadCalendar();
  return (
    <div className="dk-calendar">
      <label className="wg-button">{load.isPending ? "Loading…" : "Load calendar"}<input type="file" accept=".ics,text/calendar" disabled={load.isPending} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) load.mutate(file); }} /></label>
      <small>{loaded ? `${loaded.file_name}, ${dayMonth(loaded.loaded_at)}: ${loaded.kept} of ${loaded.events_read} entries are meetings with our companies.` : "An .ics file, for example from Outlook."} Only the day and title of these are kept, and the team sees them. Private entries are left out; a series counts with its first day only.</small>
      {load.isError && <p className="error-text" role="alert">{detailOf(load.error)}</p>}
    </div>
  );
}

function Section({ category, lines, mayChange, children }: { category: Category; lines: Line[]; mayChange: boolean; children?: ReactNode }) {
  return (
    <section>
      <h2>{CATEGORIES[category]}</h2>
      {children}
      {lines.length > 0 ? <Rows category={category} lines={lines} mayChange={mayChange} /> : <p className="muted">{EMPTY[category]}</p>}
    </section>
  );
}

function NextOnTheList({ companies }: { companies: S["NextCompany"][] }) {
  const names = useThemeNames();
  if (companies.length === 0) return null;
  return (
    <section>
      <h2>Next on the engagement list</h2>
      <table className="co-table dk-table dk-plain dk-today">
        <thead><tr><th scope="col" className="dk-company">Company</th><th scope="col">Themes</th><th aria-label="Action" className="dk-act" /></tr></thead>
        <tbody>
          {companies.map((c) => (
            <tr key={c.company_uuid}><td className="dk-company">{c.company}</td><td>{c.themes.map((t) => themeName(t, names)).join(", ")}</td><td className="dk-act"><a className="wg-button" href={logPath({ company: c.company_uuid })}>Log contact</a></td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function SetUp({ done }: { done: S["Setup"] }) {
  const steps: [text: string, what: string, href: string, link: string, done: boolean | null][] = [
    ["Load your holdings", done.holdings === null ? "You may not see holdings." : "The companies you own", "#/feeds/load/holdings", "Load holdings", done.holdings],
    ["Check the guidelines", "What you expect from companies", "#/stewardiq/standards", "Open guidelines", done.guidelines],
    ["Load your engagement list", "Companies with their themes", "#/stewardiq/companies", "Open companies", false],
    ["Log the first contact", "A call, a meeting or a letter", logPath(), "Log contact", done.first_contact],
  ];
  const finished = steps.flatMap(([text, , , , isDone]) => (isDone ? [text.replace(/^./, (c) => c.toLowerCase())] : []));
  return (
    <section>
      <h2>Set up in four steps</h2>
      <ol className="dk-setup">
        {steps.filter(([, , , , isDone]) => !isDone).map(([text, what, href, link]) => (
          <li key={text}><i aria-hidden="true" /><p><b>{text}</b><small>{what}</small></p><a className="wg-button" href={href}>{link}</a></li>
        ))}
      </ol>
      {finished.length > 0 && <p className="muted">Done: {finished.join(", ")}.</p>}
    </section>
  );
}

function Loaded({ today, mayChange }: { today: S["Today"]; mayChange: boolean }) {
  const [picked, setPicked] = useState<Category | null>(null);
  const [ahead, setAhead] = useState<Ahead>("30");
  const lines = within(today.waiting, Number(ahead));
  const of = (category: Category) => lines.filter((l) => l.category === category);
  const shown = picked ? [picked] : SECTIONS.filter((c) => of(c).length > 0);
  return (
    <div className="dk-engagement">
      {today.setup && <SetUp done={today.setup} />}
      {!(today.setup && today.waiting.length === 0) && (
        <>
          <Categories lines={lines} picked={picked} onPick={setPicked} />
          {shown.length === 0 && <p>Nothing is waiting for you.</p>}
          {shown.map((c) => (
            <Section key={c} category={c} lines={of(c)} mayChange={mayChange}>
              {c === "approaching" && <Switch label="How far ahead" options={{ 30: "30 days", 60: "60 days", 90: "90 days" }} value={ahead} onChange={setAhead} />}
              {c === "meetings" && mayChange && <CalendarFile loaded={today.calendar} />}
            </Section>
          ))}
        </>
      )}
      <NextOnTheList companies={today.next} />
    </div>
  );
}

/** `#/stewardiq` (spec engagement-desk, slice 5): what waits for a person, in categories (spec today-categories). */
export function TodayPage() {
  const me = useMe();
  const [picked, setScope] = useState<Scope | null>(null);
  const scope = picked ?? (me && !me.approves_own ? "mine" : "team"); // without a sign-in nobody leads anything
  const today = useToday(scope, !!me);
  return (
    <Frame title="Today">
      <div className="pf-filters dk-bar">
        <DeskSearch />
        <span className="pf-end"><Switch label="Whose" options={{ mine: "Mine", team: "Whole team" }} value={scope} onChange={setScope} /></span>
      </div>
      <Waiting query={today} what="Today's list" />
      {today.data && <Loaded today={today.data} mayChange={me?.role !== "viewer"} />}
    </Frame>
  );
}
