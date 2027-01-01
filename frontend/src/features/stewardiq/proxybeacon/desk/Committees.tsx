import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EvidenceRow } from "../../../../components/EvidencePane";
import { filingSrc } from "../reviews";
import { Icon } from "../../../../components/Icon";
import { Suggest } from "../../../../components/ui/Combobox";
import { deskApi, deskKeys, type Committee, type CommitteeIn } from "../deskApi";
import { errorDetail } from "../votes";

// The committees a proxy statement names, with their chair and the quote: an analyst enters them (the engine holds the responsible person to them).

const TOPICS: [CommitteeIn["topics"][number], string][] = [["environment", "Environment"], ["social", "Social"], ["audit", "Audit"]];
/** `chair` and `members` are best names from the ballot: the backend compares them exactly with the nominees. `membersOther` is for names the ballot does not have. */
type Form = { name: string; topics: CommitteeIn["topics"]; chair: string; members: string[]; membersOther: string; page: string; quote: string };
const BLANK: Form = { name: "", topics: [], chair: "", members: [], membersOther: "", page: "", quote: "" };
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
      name: form.name.trim(), topics: form.topics, chair: form.chair.trim(), members: [...form.members, ...names(form.membersOther)],
      document_id: documentId ?? "", page: form.page ? Number(form.page) : null, quote: form.quote.trim(),
    };
    save.mutate([...committees.filter((c) => c.name !== entered.name).map(asInput), entered]);
  };
  const toggle = (t: CommitteeIn["topics"][number]) => setForm({ ...form, topics: form.topics.includes(t) ? form.topics.filter((x) => x !== t) : [...form.topics, t] });
  const edit = (c: Committee) => setForm({
    name: c.name, topics: c.topics, chair: c.chair,
    members: c.members.filter((m) => people.includes(m)), membersOther: c.members.filter((m) => !people.includes(m)).join(", "), page: c.page ? String(c.page) : "", quote: c.quote,
  });
  const toggleMember = (p: string) => setForm({ ...form, members: form.members.includes(p) ? form.members.filter((x) => x !== p) : [...form.members, p] });
  return (
    <div className="pd-detail dk-committees">
      <p className="pd-quiet">The committees the proxy statement names. The engine holds the chair or the members of a committee responsible for its topic.</p>
      {list.isError && <p className="error-text" role="alert">{errorDetail(list.error)}</p>}
      {list.isSuccess && committees.length === 0 && <p>No committee entered yet.</p>}
      <ul className="dk-committee-list">
        {committees.map((c, n) => (
          <li key={c.name}>
            <strong>{c.name}</strong>
            <span className="pd-quiet"> {c.topics.map((t) => TOPICS.find(([k]) => k === t)?.[1] ?? t).join(", ")}</span>
            <div>Chair: {c.chair}</div>
            {c.members.length > 0 && <div className="pd-quiet">Members: {c.members.join(", ")}</div>}
            <div className="pd-quiet">Entered by {c.by}</div>
            <EvidenceRow open={n === 0} source={{ title: "Proxy statement", src: filingSrc(c.document_id), page: c.page, quote: c.quote }} />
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
          <label>Chair<Suggest options={people} value={form.chair} onChange={(chair) => setForm({ ...form, chair })} /></label>
          {form.chair.trim() && !people.includes(form.chair.trim()) && <p className="pd-quiet pd-wide">This name is not a nominee on the ballot, so the committee will not be matched to a director.</p>}
          {people.length > 0 && (
            <fieldset className="pd-wide"><legend>Members on the ballot</legend>
              {people.map((p) => <label key={p} className="dk-check"><input type="checkbox" checked={form.members.includes(p)} onChange={() => toggleMember(p)} />{p}</label>)}
            </fieldset>
          )}
          <label className="pd-wide">Other members<input type="text" value={form.membersOther} placeholder="Names of members who are not on the ballot, separated by commas" onChange={(e) => setForm({ ...form, membersOther: e.target.value })} /></label>
          <label>Page<input type="number" min={1} value={form.page} onChange={(e) => setForm({ ...form, page: e.target.value })} /></label>
          <label className="pd-wide">Quote from the proxy statement<textarea rows={3} value={form.quote} onChange={(e) => setForm({ ...form, quote: e.target.value })} /></label>
          <div className="pd-dockrow pd-wide">
            <button type="submit" disabled={save.isPending || !documentId || !form.name.trim() || !form.chair.trim() || !form.quote.trim() || form.topics.length === 0} aria-busy={save.isPending}><Icon name="Save" />Save committee</button>
            {!documentId && <span className="pd-quiet">Load the proxy statement first.</span>}
          </div>
          {save.isError && <p className="error-text pd-wide" role="alert">{errorDetail(save.error)}</p>}
        </form>
      )}
    </div>
  );
}
