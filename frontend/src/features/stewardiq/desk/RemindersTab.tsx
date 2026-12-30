import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { useEngagementList } from "./api";
import { Field } from "./DeskForm";
import { Waiting } from "./DeskPage";
import { useEngagements } from "./engagementApi";
import { yearOf } from "./engagementList";
import { teamOf } from "./standards";
import { useControlSettings, useSaveControl } from "./trackerApi";
import { Icon } from "../../../components/Icon";

type Member = S["TeamMember"];
type Row = Member & { key: string };
const FIELDS = [["name", "Name", "text"], ["email", "E-mail", "email"], ["manager_name", "Line manager", "text"], ["manager_email", "E-mail of the line manager", "email"]] as const;
const row = (m: Partial<Member>): Row => ({ name: "", email: "", manager_name: "", manager_email: "", ...m, key: crypto.randomUUID() });

/** The form's answers as text, without the version that every save counts up. */
const formOf = ({ version: _, ...answers }: { version: number }) => JSON.stringify(answers);

function Form({ settings, leads }: { settings: S["ControlSettings"]; leads: string[] }) {
  const mayChange = useMe()?.role === "approver";
  const [on, setOn] = useState(settings.reminders_on);
  const [after, setAfter] = useState(String(settings.escalate_after));
  // who leads something and is not set up yet stands below the stored people
  const [team, setTeam] = useState<Row[]>(() => [...settings.team, ...leads.filter((n) => !settings.team.some((m) => m.name.toLowerCase() === n.toLowerCase())).map((name) => ({ name }))].map(row));
  const save = useSaveControl();
  const [savedAs, setSavedAs] = useState(""); // what the last save held: "Saved" stands only while the form still says the same
  const set = (key: string, field: keyof Member, value: string) => setTeam((all) => all.map((m) => (m.key === key ? { ...m, [field]: value } : m)));
  const complete = team.filter((m) => m.email.trim());
  const body = { version: settings.version, reminders_on: on, escalate_after: Number(after), team: complete.map(({ key: _, ...m }) => m) };
  return (
    <form className="dk-add dk-reminders" onSubmit={(e) => { e.preventDefault(); save.mutate(body, { onSuccess: () => setSavedAs(formOf(body)) }); }}>
      <div className="dk-row"><span>Reminders</span>
        <div className="dk-choice"><div><label><input type="checkbox" checked={on} disabled={!mayChange} onChange={(e) => setOn(e.target.checked)} />Send e-mails</label>{!mayChange && <small>An approver can change this.</small>}</div></div>
      </div>
      <div className="dk-row"><span>To the lead</span><p>7, 14 and 21 days after a meeting without an entry in Aladdin</p></div>
      <Field label="Days until the line manager" note="Counted from the meeting. The lead gets a copy. Each e-mail comes at least a week after the one before."><input type="number" className="dk-days" required min={22} max={90} disabled={!mayChange} value={after} onChange={(e) => setAfter(e.target.value)} /></Field>
      <section>
        <h2>Who gets them</h2>
        <div className={team.length > 10 ? "scroll-box" : undefined}>
          <table className="co-table dk-table dk-plain dk-mails">
            <thead><tr>{FIELDS.map(([id, label]) => <th key={id} scope="col">{label}</th>)}<th aria-label="Action" /></tr></thead>
            <tbody>
              {team.map((m, i) => (
                <tr key={m.key}>
                  {FIELDS.map(([id, label, type]) => <td key={id}><input type={type} aria-label={`${label}, row ${i + 1}`} placeholder={label} required={id === "name" && !!m.email} disabled={!mayChange} value={m[id]} onChange={(e) => set(m.key, id, e.target.value)} /></td>)}
                  <td>{mayChange && <button type="button" className="link-button" aria-label={`Remove ${m.name || `row ${i + 1}`}`} onClick={() => setTeam((all) => all.filter((o) => o.key !== m.key))}>Remove</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {team.length === 0 && <p className="muted">None yet.</p>}
        <p className="muted">The name is the one of the lead in ARP. People without an e-mail address are not stored.</p>
        {mayChange && <button type="button" className="wg-button" onClick={() => setTeam((all) => [...all, row({})])}><Icon name="Add" />Add person</button>}
      </section>
      {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
      {mayChange && <div className="dk-actions"><button type="submit" className="btn-primary" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>{save.isSuccess && savedAs === formOf(body) && <span className="muted" role="status">Saved</span>}</div>}
    </form>
  );
}

/** `#/stewardiq/settings/reminders` (spec outlook-tracker-control). */
export function RemindersTab() {
  const settings = useControlSettings();
  const open = useEngagements("open");
  const list = useEngagementList(yearOf(null));
  if (!settings.data) return <Waiting query={settings} />;
  if (!open.data) return <Waiting query={open} />;
  if (!list.data) return <Waiting query={list} />;
  return <Form key={settings.data.version} settings={settings.data} leads={teamOf(open.data, list.data.companies).map((p) => p.name)} />;
}
