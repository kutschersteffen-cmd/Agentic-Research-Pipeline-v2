import { useState } from "react";
import type { S } from "../../../types";
import { dayMonth } from "../../../lib/issuer360";
import { FindCompany, type Picked } from "./AddCompany";
import { DeskForm, Field } from "./DeskForm";
import { Waiting } from "./DeskPage";
import { TRACKER, type Meeting } from "./tracker";
import { tracker, useDraft, useTrackerChange } from "./trackerApi";

export type Act = "create" | "link" | "dismiss" | "assign" | "lead";
type Props = { meeting: Meeting; onDone: () => void };

function EntryForm({ meeting, draft, onDone }: Props & { draft: S["EntryDraft"] }) {
  const [subject, setSubject] = useState(draft.subject);
  const [text, setText] = useState(draft.text);
  const [looked, setLooked] = useState(false);
  const send = useTrackerChange();
  return (
    <DeskForm list={TRACKER} title="Create entry in Aladdin" save="Create entry" onCancel={onDone} pending={send.isPending} error={send.error}
      onSave={() => send.mutate(() => tracker.create(meeting.id, { subject, text, looked }), { onSuccess: onDone })}>
      <div className="dk-row"><span>Company</span><p>{meeting.company}</p></div>
      <div className="dk-row"><span>Code in Aladdin</span><p>{draft.company_code ?? "None known, so the entry cannot be created from here"}</p></div>
      <div className="dk-row"><span>Day of the meeting</span><p>{dayMonth(meeting.day)}</p></div>
      {meeting.topics.length > 0 && <div className="dk-row"><span>Open topics</span><p>{meeting.topics.join(", ")}</p></div>}
      <Field label="Title"><input required maxLength={500} value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
      <Field label="Note" note={draft.text ? "From the contact logged in ARP. The whole firm may read it in Aladdin, as its permissions say." : "Who has access to the entry in Aladdin reads it."}><textarea required rows={10} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      {meeting.create_unsure && (
        <div className="dk-row"><span>Second try</span>
          <div className="dk-choice"><div><label><input type="checkbox" required checked={looked} onChange={(e) => setLooked(e.target.checked)} />I looked in Aladdin: the entry is not there</label><small>The first try got no answer, so the entry may exist already.</small></div></div>
        </div>
      )}
    </DeskForm>
  );
}

function Create({ meeting, onDone }: Props) {
  const draft = useDraft(meeting.id);
  return draft.data ? <EntryForm meeting={meeting} draft={draft.data} onDone={onDone} /> : <Waiting query={draft} />;
}

function Link({ meeting, onDone }: Props) {
  const [id, setId] = useState("");
  const send = useTrackerChange();
  return (
    <DeskForm list={TRACKER} title="Link an entry" save="Link entry" onCancel={onDone} pending={send.isPending} error={send.error}
      onSave={() => send.mutate(() => tracker.link(meeting.id, id.trim()), { onSuccess: onDone })}>
      <div className="dk-row"><span>Meeting</span><p>{meeting.title}, {dayMonth(meeting.day)}</p></div>
      {meeting.free_entries.length > 0 && (
        <div className="dk-row"><span>Entries about {meeting.company}</span>
          <div className={`dk-choice${meeting.free_entries.length > 10 ? " scroll-box" : ""}`}>
            {meeting.free_entries.map((e) => <label key={e.id}><input type="radio" name="entry" checked={id === e.id} onChange={() => setId(e.id)} />{e.subject}, {dayMonth(e.day)}</label>)}
          </div>
        </div>
      )}
      <Field label="Id in Aladdin" note={meeting.free_entries.length > 0 ? "Pick an entry above or type its id." : "It stands on the entry in Aladdin."}><input required value={id} onChange={(e) => setId(e.target.value)} /></Field>
    </DeskForm>
  );
}

function Dismiss({ meeting, onDone }: Props) {
  const [reason, setReason] = useState("");
  const send = useTrackerChange();
  return (
    <DeskForm list={TRACKER} title="Not an engagement" save="Leave out" onCancel={onDone} pending={send.isPending} error={send.error}
      onSave={() => send.mutate(() => tracker.dismiss(meeting.id, reason), { onSuccess: onDone })}>
      <div className="dk-row"><span>Meeting</span><p>{meeting.title}, {dayMonth(meeting.day)}</p></div>
      <Field label="Why" note="It then needs no entry and nobody is reminded. You can take this back."><input required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </DeskForm>
  );
}

function Assign({ meeting, onDone }: Props) {
  const [company, setCompany] = useState<Picked | null>(meeting.company_uuid ? { id: meeting.company_uuid, name: meeting.company ?? "", isin: null } : null);
  const send = useTrackerChange();
  return (
    <DeskForm list={TRACKER} title="An engagement with" save={company ? "Save" : undefined} onCancel={onDone} pending={send.isPending} error={send.error}
      onSave={() => company && send.mutate(() => tracker.assign(meeting.id, { company_uuid: company.id }), { onSuccess: onDone })}>
      <div className="dk-row"><span>Meeting</span><p>{meeting.title}, {dayMonth(meeting.day)}</p></div>
      <div className="dk-row"><span>Company</span>
        {company ? <p className="dk-picked"><b>{company.name}</b><button type="button" className="link-button" onClick={() => setCompany(null)}>Choose another</button></p> : <FindCompany onPick={setCompany} />}
      </div>
    </DeskForm>
  );
}

function Lead({ meeting, team, onDone }: Props & { team: string[] }) {
  const [lead, setLead] = useState("");
  const send = useTrackerChange();
  return (
    <DeskForm list={TRACKER} title="Engagement lead" save="Save" onCancel={onDone} pending={send.isPending} error={send.error}
      onSave={() => send.mutate(() => tracker.assign(meeting.id, { lead }), { onSuccess: onDone })}>
      <div className="dk-row"><span>Meeting</span><p>{meeting.title}, {dayMonth(meeting.day)}</p></div>
      <Field label="Who led it" note="They get the reminders."><select required value={lead} onChange={(e) => setLead(e.target.value)}><option value="">Choose</option>{team.map((n) => <option key={n}>{n}</option>)}</select></Field>
    </DeskForm>
  );
}

/** The form a button of a meeting opens, in the place of the lists. */
export function TrackerForm({ act, meeting, team, onDone }: Props & { act: Act; team: string[] }) {
  if (act === "create") return <Create meeting={meeting} onDone={onDone} />;
  if (act === "link") return <Link meeting={meeting} onDone={onDone} />;
  if (act === "dismiss") return <Dismiss meeting={meeting} onDone={onDone} />;
  return act === "assign" ? <Assign meeting={meeting} onDone={onDone} /> : <Lead meeting={meeting} team={team} onDone={onDone} />;
}
