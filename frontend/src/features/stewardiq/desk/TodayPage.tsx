import { useState, type ReactNode } from "react";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { isLate } from "../../data_hub/companies/stewardshipPage";
import { Switch } from "../voting/Switch";
import { logPath } from "./contacts";
import { DeskSearch } from "./DeskSearch";
import { Frame, Waiting } from "./DeskPage";
import { themeName } from "./engagementList";
import { engagementPath } from "./engagements";
import { campaignPath } from "./letters";
import { reportPath } from "./reports/reports";
import { useThemeNames } from "./standardsApi";
import { useToday, type Scope } from "./todayApi";

type Line = S["Line"] | S["WaitingLine"];

type Column<T> = { name: string; cell: (line: T) => ReactNode; className?: string };
/** The page of the engagement, the letters or the report a line is about. */
function pageOf(l: Line): string {
  if (l.engagement_id) return engagementPath(l.engagement_id);
  if ("campaign_id" in l && l.campaign_id) return campaignPath(l.campaign_id);
  return reportPath("report_id" in l ? l.report_id! : "");
}
const COMPANY: Column<Line> = { name: "Company", cell: (l) => <a href={pageOf(l)}>{l.company}</a>, className: "dk-company" };
const due = (l: Line) => <span className={isLate(l.due) ? "dk-amber" : undefined}>{l.due ? dayMonth(l.due) : "—"}</span>;

type PartProps<T> = { title: string; find: string; rows: T[]; columns: Column<T>[]; none: ReactNode };

/** One part of the page; longer than ten rows it scrolls and gets a search. */
function Part<T extends Line>({ title, find, rows, columns, none }: PartProps<T>) {
  const { shown, search } = useListSearch(rows, (l) => `${l.company} ${l.text}`, `Search ${find}`);
  return (
    <section>
      <h2>{title}</h2>
      {search}
      {rows.length === 0 ? none : (
        <div className={rows.length > 10 ? "scroll-box" : undefined}>
          <table className="co-table dk-table dk-plain dk-today">
            <thead><tr>{columns.map((c) => <th key={c.name} scope="col" className={c.className}>{c.name}</th>)}</tr></thead>
            <tbody>{shown.map((l, i) => <tr key={i}>{columns.map((c) => <td key={c.name} className={c.className}>{c.cell(l)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function actHref(line: S["WaitingLine"]): string {
  const { kind, company_uuid, engagement_id } = line;
  if (!engagement_id) return pageOf(line);
  if (kind === "next_step") return logPath({ company: company_uuid, engagement: engagement_id });
  return engagementPath(engagement_id, kind === "letter" || kind === "legal_check" ? "letter" : undefined);
}

/** The button of a waiting line leads to where it is done; the engagement's page holds everything but the contact form. */
function Act({ line }: { line: S["WaitingLine"] }) {
  return <a className="wg-button" href={actHref(line)}>{line.action}</a>;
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
  return (
    <section>
      <h2>Set up in four steps</h2>
      <ol className="dk-setup">
        {steps.map(([text, what, href, link, isDone]) => (
          <li key={text} data-done={isDone || undefined}><i aria-hidden="true" /><p><b>{text}</b><small>{isDone ? "Done" : what}</small></p><a className="wg-button" href={href}>{link}</a></li>
        ))}
      </ol>
    </section>
  );
}

function Loaded({ today }: { today: S["Today"] }) {
  return (
    <div className="dk-engagement">
      {today.setup && <SetUp done={today.setup} />}
      {!(today.setup && today.waiting.length === 0) && (
        <Part title="Needs you" find="what is waiting" rows={today.waiting} none={<p>Nothing is waiting for you.</p>} columns={[
          COMPANY, { name: "What is waiting", cell: (l) => l.text }, { name: "Due", cell: due, className: "dk-day" },
          { name: "", cell: (l) => <Act line={l} />, className: "dk-act" }]} />
      )}
      <NextOnTheList companies={today.next} />
      {today.planned.length > 0 && <Part title="Planned meetings" find="meetings" rows={today.planned} none={null} columns={[COMPANY, { name: "What", cell: (l) => l.text }, { name: "When", cell: due, className: "dk-day" }]} />}
      {today.promises.length > 0 && <Part title="Promises companies made to us" find="promises" rows={today.promises} none={null} columns={[COMPANY, { name: "Promise", cell: (l) => l.text }, { name: "Due", cell: due, className: "dk-day" }]} />}
    </div>
  );
}

/** `#/stewardiq` (spec engagement-desk, slice 5): what waits for a person, what is planned and what companies promised. */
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
      <Waiting query={today} />
      {today.data && <Loaded today={today.data} />}
    </Frame>
  );
}
