import "./standards.css";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { useEngagementList } from "./api";
import { Frame, Waiting } from "./DeskPage";
import { Field } from "./DeskForm";
import { useEngagements } from "./engagementApi";
import { yearOf } from "./engagementList";
import { ESCALATIONS, type EscalationStep } from "./engagements";
import { RemindersTab } from "./RemindersTab";
import { teamOf } from "./standards";
import { EmptyCard } from "../../../components/EmptyCard";
import { standards, useDeskSettings, useStandardsChange } from "./standardsApi";
import { Icon } from "../../../components/Icon";
import { TargetsTab } from "./TargetsTab";
import { Wording } from "./Wording";
import { GAP } from "../../../lib/gap";

const PAGE = "#/stewardiq/settings";
const TABS = [["checks", PAGE, "Escalation and checks"], ["team", `${PAGE}/team`, "Team"], ["reminders", `${PAGE}/reminders`, "Reminders"], ["targets", `${PAGE}/targets`, "Targets"], ["data", `${PAGE}/data`, "Data"], ["wording", `${PAGE}/wording`, "Wording"]];

const WHO: Partial<Record<EscalationStep, string>> = {
  private_engagement: "Lead", written_escalation_to_board: "Lead", escalation_to_chair: "Lead", vote_against_management: "Head of stewardship",
  file_or_cofile_resolution: "Head of stewardship", public_statement: "Head of stewardship",
};

function ChecksForm({ settings }: { settings: S["DeskSettings"] }) {
  const role = useMe()?.role;
  const [days, setDays] = useState(String(settings.no_reply_days));
  const [stalled, setStalled] = useState(String(settings.stalled_days));
  const [second, setSecond] = useState(settings.second_reader_reports);
  const [names, setNames] = useState(settings.our_names.join(", "));
  const ourNames = names.split(",").map((n) => n.trim()).filter(Boolean);
  const save = useStandardsChange();
  const changed = Number(days) !== settings.no_reply_days || Number(stalled) !== settings.stalled_days || second !== settings.second_reader_reports || ourNames.join() !== settings.our_names.join();
  const mayApprove = role === "approver";
  return (
    <form className="dk-add" onSubmit={(e) => { e.preventDefault(); save.mutate(() => standards.settings({ ...settings, no_reply_days: Number(days), stalled_days: Number(stalled), second_reader_reports: second, our_names: ourNames })); }}>
      <Field label="No reply after, days" note="An unanswered letter or e-mail then asks for a decision."><input type="number" className="dk-days" required min={7} max={365} disabled={role === "viewer"} value={days} onChange={(e) => setDays(e.target.value)} /></Field>
      <Field label="Stalled after, days" note="An engagement without a contact, a new step or a next date then stands under Stalled on Today."><input type="number" className="dk-days" required min={30} max={730} disabled={role === "viewer"} value={stalled} onChange={(e) => setStalled(e.target.value)} /></Field>
      <Field label="Our names in company documents" note="Separated by commas, each with 3 characters or more, also a coalition we belong to. VOICE level 5 needs one of them in a quote of the company."><input disabled={role === "viewer"} pattern={NAMES} title="Names separated by commas, each with 3 characters or more" value={names} onChange={(e) => setNames(e.target.value)} /></Field>
      <div className="dk-row"><span>Counts as engaged in a year</span><p>A meeting, a call or a shareholder meeting. A letter or an e-mail only with a reply.</p></div>
      <div className="dk-row"><span>Read by a second person</span>
        <div className="dk-choice">
          <p>Letters, always</p>
          <div><label><input type="checkbox" checked={second} disabled={!mayApprove} onChange={(e) => setSecond(e.target.checked)} />Reports</label>{!mayApprove && <small>An approver can change this.</small>}</div>
        </div>
      </div>
      <div className="dk-row"><span>US companies</span><p>Legal reads every letter, always</p></div>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      {role !== "viewer" && <div className="dk-actions"><button type="submit" className="btn-primary" disabled={!changed || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>{save.isSuccess && !changed && <span className="muted" role="status">Saved</span>}</div>}
    </form>
  );
}

function Checks() {
  const settings = useDeskSettings();
  return (
    <div className="dk-engagement">
      <section>
        <h2>Escalation steps</h2>
        <table className="co-table dk-table dk-plain dk-steps">
          <thead><tr><th scope="col">Step</th><th scope="col">What</th><th scope="col">Who agrees</th></tr></thead>
          <tbody>{(Object.keys(ESCALATIONS) as EscalationStep[]).map((step, i) => <tr key={step}><td>{i + 1}</td><td>{ESCALATIONS[step]}</td><td>{WHO[step]}</td></tr>)}</tbody>
        </table>
      </section>
      <Waiting query={settings} />
      {settings.data && <ChecksForm key={settings.data.version} settings={settings.data} />}
    </div>
  );
}

function Team() {
  const year = yearOf(null);
  const open = useEngagements("open");
  const list = useEngagementList(year);
  const team = teamOf(open.data ?? [], list.data?.companies ?? []);
  const { shown, search } = useListSearch(team, (p) => p.name, "Search people");
  if (!open.data) return <Waiting query={open} />;
  if (!list.data) return <Waiting query={list} />;
  return (
    <>
      <p className="muted">Everyone who leads an open engagement or a company on the engagement list {year}.</p>
      {search}
      {team.length === 0 ? <EmptyCard title="No lead yet" text="Everyone who leads an open engagement appears here with their companies."><a className="button-link" href="#/engagements/new">Choose a lead</a></EmptyCard> : (
        <div className="scroll-box" tabIndex={0} role="region" aria-label="Team">
          <table className="co-table dk-table dk-plain dk-people">
            <thead><tr><th scope="col">Name</th><th scope="col" className="r">Open engagements</th><th scope="col" className="r">Companies on the list</th></tr></thead>
            <tbody>{shown.map((p) => <tr key={p.name}><td>{p.name}</td><td className="r dk-n-open">{p.open}</td><td className="r dk-n-listed">{p.listed}</td></tr>)}</tbody>
          </table>
        </div>
      )}
    </>
  );
}

const SOURCES = [["sample", "Synthetic sample"], ["portfolio", "Portfolio holdings"]] as const;

/** `Companies covered`: which companies the house programme works on, the synthetic sample or what the portfolios hold. */
export function CompaniesCovered() {
  const cache = useQueryClient();
  const reviewer = useMe()?.name ?? "";
  const key = ["stewardiq", "house-universe"];
  const info = useQuery({ queryKey: key, queryFn: () => api.getHouseUniverse() });
  const choose = useMutation({
    mutationFn: (source: "sample" | "portfolio") => api.setHouseUniverse({ source }),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  if (!info.data) return <Waiting query={info} />;
  return (
    <section className="dk-covered">
      <h2>Companies covered</h2>
      <div className="seg" role="group" aria-label="Companies covered">
        {SOURCES.map(([source, label]) => (
          <button key={source} type="button" aria-pressed={info.data.source === source} disabled={choose.isPending || (!reviewer.trim() && info.data.source !== source)} onClick={() => info.data.source !== source && choose.mutate(source)}>{label}</button>
        ))}
      </div>
      <p className="muted">
        {info.data.issuers.toLocaleString("en-US")} companies{info.data.set_by ? `${GAP}set by ${info.data.set_by}` : ""}
        {!reviewer.trim() && `${GAP}enter your name under Account on the left rail to change it`}
      </p>
      {choose.isError && <p className="error-text" role="alert">{detailOf(choose.error)}</p>}
    </section>
  );
}

function Data() {
  const list = useEngagementList(yearOf(null));
  if (!list.data) return <Waiting query={list} />;
  const { held_companies: held, holdings_as_of: day } = list.data;
  const holdings = held === null ? "You may not see holdings." : day ? `${held.toLocaleString("en")} companies, as of ${dayMonth(day)}` : "No holdings loaded";
  return (
    <>
    <CompaniesCovered />
    <table className="co-table dk-table dk-plain dk-sources">
      <thead><tr><th scope="col">Source</th><th scope="col">What it brings</th><th scope="col" aria-label="Action" /></tr></thead>
      <tbody>
        <tr><td>Holdings</td><td className="dk-of">{holdings}</td><td><a className="wg-button" href="#/feeds/load/holdings">Load holdings</a></td></tr>
        <tr><td>Financed emissions</td><td className="dk-of">Per company from Portfolios: the value we hold and the emissions the company reports or that are estimated</td><td /></tr>
        <tr><td>Facts for expectations</td><td className="dk-of">Published company values from Data Hub, with their source</td><td /></tr>
      </tbody>
    </table>
    </>
  );
}

const NAME = String.raw`\s*[^,\s][^,]+[^,\s]\s*`;
const NAMES = `${NAME}(,${NAME})*,?\\s*`;

/** `#/stewardiq/settings[/team|/reminders|/targets|/data|/wording]` (spec engagement-desk, slice 4). */
export function SettingsPage({ tab = "checks" }: { tab?: string }) {
  return (
    <Frame title="Settings">
      <nav className="tabs" aria-label="Settings">
        {TABS.map(([name, href, label]) => <a key={name} href={href} aria-current={name === tab ? "page" : undefined}>{label}</a>)}
      </nav>
      {tab === "team" ? <Team /> : tab === "reminders" ? <RemindersTab /> : tab === "targets" ? <TargetsTab /> : tab === "data" ? <Data /> : tab === "wording" ? <Wording /> : <Checks />}
    </Frame>
  );
}
