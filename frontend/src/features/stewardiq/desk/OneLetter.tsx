import "./letters.css";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { Waiting } from "./DeskPage";
import { DeskForm, Field } from "./DeskForm";
import { engagementPath, type OnePage } from "./engagements";
import { AskFirst, Download, MarkAsSent, Paper } from "./LetterParts";
import { firstWords, LEGAL_FIRST, mayApprove, type Draft } from "./letters";
import { downloadDraft, drafts, useDraftChange, useDrafts } from "./lettersApi";
import type { InteractionType } from "../../../types";
import { RecordCheck } from "./RecordCheck";
import { valueText } from "./standards";
import { useFields } from "./useFields";
import { Icon } from "../../../components/Icon";
import { storing } from "../../../lib/storing";

type Place = { start: number; end: number };
type EditorProps = { page: OnePage; draft?: Draft; at?: Place; onSaved?: () => void; onCancel: () => void };

/** Writes the letter. `at` is the sentence to rewrite. */
function Editor({ page, draft, at, onSaved, onCancel }: EditorProps) {
  const start = draft ?? { ...firstWords(page), recipient: "", type: "letter" };
  const { form, bind } = useFields({ type: start.type, recipient: start.recipient ?? "", subject: start.subject ?? "", text: start.text });
  const save = useDraftChange();
  const words = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (at) { words.current?.focus(); words.current?.setSelectionRange(at.start, at.end); } }, [at]);
  const send = () => (draft
    ? drafts.edit(draft.draft_id, { version: draft.version, recipient: form.recipient, subject: form.subject, text: form.text })
    : drafts.create({ ...form, type: form.type as "letter" | "email", company_id: page.company_id, issue_id: page.engagement_id }));
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title={`Letter to ${page.company}`} save="Save" onSave={() => save.mutate(send, { onSuccess: onSaved })} onCancel={onCancel} pending={save.isPending} error={save.error}>
      {!draft && <Field label="Kind"><select {...bind("type")}><option value="letter">Letter</option><option value="email">E-mail</option></select></Field>}
      <Field label="Recipient"><input placeholder="Chair of the board" {...bind("recipient")} /></Field>
      <Field label="Subject"><input required {...bind("subject")} /></Field>
      <Field label="Text" note={draft ? undefined : "Filled in from the goal, what falls short and the next step."}><textarea ref={words} rows={18} required {...bind("text")} /></Field>
    </DeskForm>
  );
}

type PartProps = { draft: Draft; mayChange: boolean; onRewrite: (at: Place) => void };

/** Phrases of the style check and sentences that press the company; each is rewritten or stays with a reason. */
function Wording({ draft, mayChange, onRewrite }: PartProps) {
  const keep = useDraftChange();
  const { kept, style_flags: flags, pressure } = draft;
  const rewrite = (at: Place) => mayChange && <button type="button" className="link-button" onClick={() => onRewrite(at)}>Rewrite</button>;
  if (flags.length + pressure.length === 0) return <p className="muted">Nothing stands out.</p>;
  return (
    <ul className="dk-checks">
      {flags.map((f) => <li key={f.start}><p>“{f.match}”<small>{f.suggestion}</small></p>{rewrite(f)}</li>)}
      {pressure.map((p) => (
        <li key={p.start}>
          <p>“{p.sentence}”<small>{kept[p.sentence] ? `Stays: ${kept[p.sentence]}` : "This puts pressure on the company."}</small></p>
          <span className="dk-links">
            {rewrite(p)}
            {mayChange && !kept[p.sentence] && <AskFirst link button="Keep" label="Why it stays" pending={keep.isPending} onSave={(why) => keep.mutate(() => storing(() => drafts.edit(draft.draft_id, { version: draft.version, kept: { ...kept, [p.sentence]: why } })))} />}
          </span>
        </li>
      ))}
      {keep.isError && <li className="error-text" role="alert">{detailOf(keep.error)}</li>}
    </ul>
  );
}

/** Letters to US companies wait for Legal; for a company nobody linked a person decides. */
function LegalCheck({ draft, mayChange }: Omit<PartProps, "onRewrite">) {
  const save = useDraftChange();
  const { legal, legal_check: check } = draft;
  if (check) return <p>Checked by {check.checked_by} on {dayMonth(check.checked_on)}. <span className="muted">{check.note}</span></p>;
  if (legal === "not_needed") return <p className="muted">Not a US company, so no check is needed.</p>;
  return (
    <>
      {legal === "needed" ? <p><b className="dk-amber">{LEGAL_FIRST}</b></p> : <p>This company is not linked. Is it a US company? Then Legal has to read the letter first.</p>}
      {mayChange && <RecordCheck onSave={(body) => save.mutate(() => drafts.legalCheck(draft.draft_id, { ...body, version: draft.version }))} pending={save.isPending} error={save.error} />}
    </>
  );
}

function BeforeYouSend({ page, ...part }: PartProps & { page: OnePage }) {
  const used = page.not_met.filter((n) => part.draft.text.includes(n.text.replace(/\.$/, "")));
  return (
    <>
      <section><h2>Before you send</h2><h3>Wording</h3><Wording {...part} /></section>
      <section>
        <h3>Facts used</h3>
        {used.length === 0 ? <p className="muted">None from the record.</p>
          : <ul className="dk-checks">{used.map((n) => <li key={n.text}><p>{n.text}<small>Found: {valueText(n.value, n.unit)}{n.source && `, ${n.source}`}</small></p></li>)}</ul>}
      </section>
      <section><h3>US companies</h3><LegalCheck draft={part.draft} mayChange={part.mayChange} /></section>
    </>
  );
}

const INTERACTION_TYPES: InteractionType[] = ["informational", "advocacy_pressure", "other"];

/** What happens next: a second person approves or sends back, then somebody sends it and says so here. */
function NextAction({ draft, mayChange, onSent }: { draft: Draft; mayChange: boolean; onSent: () => void }) {
  const change = useDraftChange();
  const [note, setNote] = useState("");
  const me = useMe();
  const waitsForLegal = draft.legal === "needed" && !draft.legal_check;
  const flagged = draft.style_flags.length > 0 || draft.pressure.some((p) => !draft.kept[p.sentence]);
  const error = change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>;
  if (draft.status === "approved") {
    return (
      <section>
        <p><b>Approved by {draft.approved_by}</b><small>Download the letter, send it, then mark it here.</small></p>
        {mayChange && <MarkAsSent pending={change.isPending} onSent={(day) => change.mutate(async () => { await drafts.sent(draft.draft_id, day); onSent(); })} />}
        {error}
      </section>
    );
  }
  const type = mayChange && (
    <label className="field-label">Interaction type
      <select value={draft.interaction_type} disabled={change.isPending} onChange={(e) => change.mutate(() => storing(() => drafts.edit(draft.draft_id, { interaction_type: e.target.value as InteractionType })))}>
        {INTERACTION_TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
      </select>
    </label>
  );
  if (!mayApprove(draft, me)) return <section>{type}<p className="muted">A second person reads this letter before it goes out.</p>{error}</section>;
  return (
    <section>
      {type}
      {flagged && <label className="field-label">Why the marked phrases stay<input value={note} onChange={(e) => setNote(e.target.value)} /></label>}
      <span className="dk-links">
        <button type="button" className="btn-primary" disabled={change.isPending || waitsForLegal || (flagged && !note.trim())} aria-busy={change.isPending} onClick={() => change.mutate(() => drafts.approve(draft.draft_id, draft.version, note))}><Icon name="Approve" />Approve</button>
        <AskFirst button="Send back" label="What should change" pending={change.isPending} onSave={(reason) => change.mutate(() => drafts.sendBack(draft.draft_id, reason))} />
      </span>
      {error}
    </section>
  );
}

function Written({ page, draft, mayChange }: { page: OnePage; draft: Draft; mayChange: boolean }) {
  const [editing, setEditing] = useState<Place | true | null>(null);
  const navigate = useNavigate();
  if (editing) return <Editor page={page} draft={draft} at={editing === true ? undefined : editing} onSaved={() => setEditing(null)} onCancel={() => setEditing(null)} />;
  return (
    <>
      <div className="dk-bar pf-filters">
        <a href={engagementPath(page.engagement_id)}>Back to the engagement</a>
        <span className="pf-end wg-actions">
          <Download onDownload={(format) => downloadDraft(draft.draft_id, format)} />
          {mayChange && <button type="button" className="wg-button" onClick={() => setEditing(true)}><Icon name="Edit" />Edit</button>}
        </span>
      </div>
      {draft.sent_back && <p className="dk-lead"><b className="dk-amber">Sent back by {draft.sent_back.by}</b> {draft.sent_back.reason}</p>}
      <div className="dk-letter">
        <Paper {...draft} />
        <div className="dk-engagement">
          <NextAction draft={draft} mayChange={mayChange} onSent={() => void navigate(engagementPath(page.engagement_id).slice(1))} />
          <BeforeYouSend page={page} draft={draft} mayChange={mayChange} onRewrite={setEditing} />
        </div>
      </div>
    </>
  );
}

/** `#/engagements/<id>/letter`: the letter that is being written on an engagement, or a new one. */
export function OneLetter({ page, mayChange }: { page: OnePage; mayChange: boolean }) {
  const letters = useDrafts(page.engagement_id);
  const navigate = useNavigate();
  if (!letters.data) return <Waiting query={letters} />;
  const draft = letters.data.filter((d) => d.status !== "sent").at(-1);
  if (draft) return <Written page={page} draft={draft} mayChange={mayChange} />;
  const back = <a href={engagementPath(page.engagement_id)}>Back to the engagement</a>;
  if (page.result !== null || !mayChange) return <p>There is no letter in work. {back}</p>;
  return <Editor page={page} onCancel={() => void navigate(engagementPath(page.engagement_id).slice(1))} />;
}
