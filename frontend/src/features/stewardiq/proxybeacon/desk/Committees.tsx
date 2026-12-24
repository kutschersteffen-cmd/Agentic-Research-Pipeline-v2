import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { deskApi, deskKeys, type Committee, type CommitteeIn } from "../deskApi";
import { errorDetail } from "../votes";

// The committees a proxy statement names, with their chair and the quote: an analyst enters them (the engine holds the responsible person to them).

const TOPICS: [CommitteeIn["topics"][number], string][] = [["environment", "Environment"], ["social", "Social"], ["audit", "Audit"]];
/** `chair` and `members` are names from the ballot; the backend compares them exactly with the nominees. `other` is for a name the ballot does not have. */
type Form = { name: string; topics: CommitteeIn["topics"]; chair: string; chairOther: string; members: string[]; membersOther: string; page: string; quote: string };
const BLANK: Form = { name: "", topics: [], chair: "", chairOther: "", members: [], membersOther: "", page: "", quote: "" };
const OTHER = "\u0000other";
const names = (text: string): string[] => text.split(",").map((m) => m.trim()).filter(Boolean);

/** The panel `Committees`: those entered for this meeting, and for an analyst the form to enter one. Names come from the ballot or are typed. */
export function Committees({ meetingId, documentId, people, canWrite }: { meetingId: string; documentId: string | null; people: string[]; canWrite: boolean }) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: deskKeys.committees(meetingId), queryFn: () => deskApi.committees(meetingId) });
  const [form, setForm] = useState<Form>(BLANK);
  const save = useMutation({
    mutationFn: (next: CommitteeIn[]) => deskApi.putCommittees(meetingId, next),
    onSuccess: async () => { setForm(BLANK); await qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }); },
  });
  const committees = list.data ?? [];
  const asInput = (c: Committee): CommitteeIn => ({ name: c.name, topics: c.topics, chair: c.chair, members: c.members, document_id: c.document_id, page: c.page ?? null, quote: c.quote });
  const add = () => {
    const entered: CommitteeIn = {
      name: form.name.trim(), topics: form.topics, chair: chairOf(form), members: [...form.members, ...names(form.membersOther)],
      document_id: documentId ?? "", page: form.page ? Number(form.page) : null, quote: form.quote.trim(),
    };
    save.mutate([...committees.filter((c) => c.name !== entered.name).map(asInput), entered]);
  };
  const chairOf = (f: Form) => (f.chair === OTHER ? f.chairOther.trim() : f.chair);
  const toggle = (t: CommitteeIn["topics"][number]) => setForm({ ...form, topics: form.topics.includes(t) ? form.topics.filter((x) => x !== t) : [...form.topics, t] });
  const edit = (c: Committee) => setForm({
    name: c.name, topics: c.topics, chair: people.includes(c.chair) ? c.chair : OTHER, chairOther: people.includes(c.chair) ? "" : c.chair,
    members: c.members.filter((m) => people.includes(m)), membersOther: c.members.filter((m) => !people.includes(m)).join(", "), page: c.page ? String(c.page) : "", quote: c.quote,
  });
  const toggleMember = (p: string) => setForm({ ...form, members: form.members.includes(p) ? form.members.filter((x) => x !== p) : [...form.members, p] });
  return (
    <div className="pd-detail dk-committees">
      <p className="pd-quiet">The committees the proxy statement names. The engine holds the chair or the members of a committee responsible for its topic.</p>
      {list.isError && <p className="error-text" role="alert">{errorDetail(list.error)}</p>}
      {list.isSuccess && committees.length === 0 && <p>No committee entered yet.</p>}
      <ul className="dk-committee-list">
        {committees.map((c) => (
          <li key={c.name}>
            <strong>{c.name}</strong>
            <span className="pd-quiet"> {c.topics.map((t) => TOPICS.find(([k]) => k === t)?.[1] ?? t).join(", ")}</span>
            <div>Chair: {c.chair}</div>
            {c.members.length > 0 && <div className="pd-quiet">Members: {c.members.join(", ")}</div>}
            <blockquote className="pd-quote"><span className="pd-quiet">{c.page != null ? `Page ${c.page}, ` : ""}entered by {c.by}</span>“{c.quote}”</blockquote>
            {canWrite && (
              <div className="dk-committee-actions">
                <button type="button" className="secondary" onClick={() => edit(c)}><Icon name="Edit" />Edit</button>
                <button type="button" className="secondary" disabled={save.isPending} onClick={() => save.mutate(committees.filter((x) => x.name !== c.name).map(asInput))}><Icon name="Remove" />Remove</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {canWrite && (
        <form className="pd-form dk-committee-form" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <h3 className="pd-wide">Enter a committee</h3>
          <label>Name<input type="text" value={form.name} placeholder="EHS Committee" onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <fieldset><legend>Topics</legend>
            {TOPICS.map(([k, label]) => <label key={k} className="dk-check"><input type="checkbox" checked={form.topics.includes(k)} onChange={() => toggle(k)} />{label}</label>)}
          </fieldset>
          <label>Chair
            <select value={form.chair} onChange={(e) => setForm({ ...form, chair: e.target.value })}>
              <option value="">Choose from the ballot</option>
              {people.map((p) => <option key={p} value={p}>{p}</option>)}
              <option value={OTHER}>Someone who is not on the ballot</option>
            </select>
          </label>
          {form.chair === OTHER && <label>Name of the chair<input type="text" value={form.chairOther} onChange={(e) => setForm({ ...form, chairOther: e.target.value })} /></label>}
          {people.length > 0 && (
            <fieldset className="pd-wide"><legend>Members on the ballot</legend>
              {people.map((p) => <label key={p} className="dk-check"><input type="checkbox" checked={form.members.includes(p)} onChange={() => toggleMember(p)} />{p}</label>)}
            </fieldset>
          )}
          <label className="pd-wide">Other members<input type="text" value={form.membersOther} placeholder="Names of members who are not on the ballot, separated by commas" onChange={(e) => setForm({ ...form, membersOther: e.target.value })} /></label>
          <label>Page<input type="number" min={1} value={form.page} onChange={(e) => setForm({ ...form, page: e.target.value })} /></label>
          <label className="pd-wide">Quote from the proxy statement<textarea rows={3} value={form.quote} onChange={(e) => setForm({ ...form, quote: e.target.value })} /></label>
          <div className="pd-dockrow pd-wide">
            <button type="submit" disabled={save.isPending || !documentId || !form.name.trim() || !chairOf(form) || !form.quote.trim() || form.topics.length === 0} aria-busy={save.isPending}><Icon name="Save" />Save committee</button>
            {!documentId && <span className="pd-quiet">Load the proxy statement first.</span>}
          </div>
          {save.isError && <p className="error-text pd-wide" role="alert">{errorDetail(save.error)}</p>}
        </form>
      )}
    </div>
  );
}
