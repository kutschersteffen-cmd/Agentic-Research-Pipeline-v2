import { useState, type FormEvent, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { Select } from "../../../components/ui/Select";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { dateText } from "../../../lib/runs";
import type { S } from "../../../types";
import { documentHref } from "../library/format";
import { plural } from "./company360";
import { useLedgerTab } from "./companyQueries";
import { addItem, blockName, confirmVerdict, correctFit, pct, rejectItem, useInvolvement, useInvolvementChange, useRules, VERDICTS, type ActivityVerdict, type Block, type Dropped, type Item, type Overview } from "./involvement";
import { webUrl } from "./ledgerFormat";
import { VerdictText } from "./VerdictText";
import "./companyPanel.css";
import "./involvement.css";

type Place = Pick<Item, "doc_id" | "doc_year" | "page" | "quote"> & { url?: string | null };
type Fit = ActivityVerdict["fits"][number];

const EFFECT: Record<Item["effect"], string> = { for: "For involvement", against: "Against involvement", open: "Open", neutral: "Neutral" };
const EFFECTS = (Object.keys(EFFECT) as Item["effect"][]).map((value) => ({ value, label: EFFECT[value] }));
const ANSWERS = (["stated", "denied", "possible", "unlikely"] as const).map((value) => ({ value, label: value }));
const LEVELS = ["low", "medium", "high"];

/** Where a text stands: the page of the stored document or the web page, in a new tab, so the trail stays. */
function Source({ companyId, place }: { companyId: string; place: Place }) {
  const documents = (useLedgerTab(companyId, "sources").data?.content as Partial<S["SourcesContent"]> | undefined)?.documents;
  const url = webUrl(place.url);
  if (!place.doc_id) return url ? <a href={url} target="_blank" rel="noopener noreferrer">{url.replace(/^https?:\/\//, "")}</a> : <span className="muted">Source not stored</span>;
  const title = documents?.find((d) => d.doc_id === place.doc_id)?.title ?? `Document${place.doc_year ? ` of ${place.doc_year}` : ""}`;
  return <a href={documentHref(place.doc_id, place.page, place.quote ?? undefined)} target="_blank" rel="noopener noreferrer">{title}{place.page ? `, p. ${place.page}` : ""}</a>;
}

/** The form took the place of the button that opened it, so its first field takes the focus. */
const focusFirst = (form: HTMLFormElement | null) => form?.querySelector<HTMLElement>("button, input, textarea")?.focus();

/** One check of the rules with its result. */
function Check({ ok, title, children }: { ok: boolean; title: string; children: ReactNode }) {
  return (
    <li>
      <Icon name={ok ? "Approve" : "Not started"} />
      <div><b>{title}</b><span className="visually-hidden">{ok ? ", met" : ", not met"}</span><p className="muted">{children}</p></div>
    </li>
  );
}

function Checks({ o, a }: { o: Overview; a: ActivityVerdict }) {
  const rules = useRules().data;
  const judged = a.fits.flatMap((fit) => {
    const block = o.blocks.find((b) => b.id === fit.block);
    return block?.text && (block.kind === "segment" || (block.kind === "profile" && rules?.use_profile)) ? [{ block, fit }] : [];
  });
  const fits = ({ answer, level }: Fit) => answer === "denied" || (answer === "unlikely" && LEVELS.indexOf(level ?? "high") >= LEVELS.indexOf(rules?.min_confidence ?? "low"));
  const room = judged.filter(({ fit }) => !fits(fit));
  const share = o.unexplained_pct;
  return (
    <ul className="inv-checks">
      <Check ok={a.denial_counts} title="Denied by the company">
        {a.denial_counts ? "Yes, see the evidence." : a.denial_reasons.length ? `Yes, but it does not count. ${a.denial_reasons.join(" ")}` : "No denial found."}
      </Check>
      <Check ok={share !== null && !!rules && share <= rules.max_unexplained_pct} title="Revenue explained">{share === null ? "The unexplained share is not known" : `${pct(share)} unexplained`}{rules && `, limit ${rules.max_unexplained_pct} %`}.</Check>
      <Check ok={judged.length > 0 && !room.length} title="Descriptions leave no room">
        {!judged.length ? "No text to judge." : room.length ? `${room.map(({ block, fit }) => `${blockName(block)}: ${fit.answer}${fit.level ? `, ${fit.level}` : ""}`).join("; ")}.` : `${plural(judged.length, "description")} checked.`}
      </Check>
      <Check ok={!!a.search?.search_complete} title="Documents searched">
        {a.search ? <>{plural(a.search.documents, "document")}, {plural(a.search.passages, "passage")} found{a.search.search_complete ? "" : ", not complete"}. Search words: {a.search.words.join(", ")}.</> : "Not searched yet."}
      </Check>
    </ul>
  );
}

function EvidenceItem({ companyId, item, year, mayAct }: { companyId: string; item: Item; year: number | null; mayAct: boolean }) {
  const reject = useInvolvementChange(companyId, () => rejectItem(companyId, year, item.id, !item.rejected_by));
  const share = item.share_high_pct ?? item.share_low_pct;
  return (
    <li className="inv-item" data-rejected={!!item.rejected_by || undefined}>
      <p><b>{EFFECT[item.effect]}</b>{share !== null && `, ${pct(share)} of revenue`}{item.rejected_by && <span className="muted"> · rejected by {item.rejected_by}</span>}{item.added_by && <span className="muted"> · added by {item.added_by}</span>}</p>
      {item.quote && <blockquote data-box="paper">{item.quote}</blockquote>}
      {item.note && <p className="muted">{item.note}</p>}
      <div className="inv-line">
        <Source companyId={companyId} place={item} />
        {mayAct && <WorkButton className="secondary" onClick={() => reject.mutateAsync(undefined).catch(() => undefined)}><Icon name={item.rejected_by ? "Undo" : "Reject"} />{item.rejected_by ? "Take back" : "Reject"}</WorkButton>}
      </div>
      {reject.isError && <p className="error-text" role="alert">{apiMessage(reject.error)}</p>}
    </li>
  );
}

function FormFoot({ save, label, onClose }: { save: { isPending: boolean; isError: boolean; error: unknown }; label: string; onClose: () => void }) {
  return (
    <>
      {save.isError && <p className="error-text" role="alert">{apiMessage(save.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />{label}</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </>
  );
}

function AddEvidence({ companyId, activity, year, onClose }: { companyId: string; activity: string; year: number | null; onClose: () => void }) {
  const documents = (useLedgerTab(companyId, "sources").data?.content as Partial<S["SourcesContent"]> | undefined)?.documents ?? [];
  const [effect, setEffect] = useState<Item["effect"]>("for");
  const [document, setDocument] = useState(""); // empty: a web page
  const [text, setText] = useState({ note: "", quote: "", url: "", page: "", doc_year: year ? String(year) : "" });
  const field = (name: keyof typeof text) => ({ value: text[name], onChange: (e: { target: { value: string } }) => setText({ ...text, [name]: e.target.value }) });
  const save = useInvolvementChange(companyId, () => addItem(companyId, year, {
    activity, effect, note: text.note, quote: text.quote || null, doc_year: Number(text.doc_year) || null,
    ...(document ? { doc_id: document, page: Number(text.page) || null } : { url: text.url }),
  }));
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onClose }); };
  return (
    <form ref={focusFirst} className="co-form" aria-label="Add evidence" onSubmit={submit}>
      <label className="field-label">Effect<Select value={effect} options={EFFECTS} onChange={setEffect} /></label>
      <label className="field-label">Note<textarea required rows={2} {...field("note")} /></label>
      <label className="field-label">Source<Select value={document} options={[{ value: "", label: "A web page" }, ...documents.map((d) => ({ value: d.doc_id, label: d.title }))]} onChange={setDocument} /></label>
      {document
        ? <label className="field-label">Page<input type="number" min={1} step={1} {...field("page")} /></label>
        : <label className="field-label">Link<input inputMode="url" required pattern="https?://.+" title="A link that starts with https://" placeholder="https://" {...field("url")} /></label>}
      <label className="field-label">Financial year of the source<input type="number" min={1990} max={2100} step={1} {...field("doc_year")} /></label>
      <label className="field-label">Quote (optional)<textarea rows={2} {...field("quote")} /></label>
      <FormFoot save={save} label="Add" onClose={onClose} />
    </form>
  );
}

/** The form behind "Correct fit"; `dropped` is the earlier answer the last collection could not keep. */
function CorrectFit({ companyId, fit, year, dropped, onClose }: { companyId: string; fit: Fit; year: number | null; dropped?: Dropped; onClose: () => void }) {
  const before = dropped?.answer ?? fit.answer;
  const [answer, setAnswer] = useState<S["FitCorrection"]["answer"]>(before === "unclear" ? "possible" : before);
  const [note, setNote] = useState(dropped?.note ?? "");
  const save = useInvolvementChange(companyId, () => correctFit(companyId, year, fit.block, fit.activity, { answer, note }));
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(undefined, { onSuccess: onClose }); };
  return (
    <form ref={focusFirst} className="co-form" aria-label="Correct fit" onSubmit={submit}>
      <label className="field-label">The activity in this description is<Select value={answer} options={ANSWERS} onChange={setAnswer} /></label>
      <label className="field-label">Note<textarea required rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <FormFoot save={save} label="Save" onClose={onClose} />
    </form>
  );
}

function BlockFit({ companyId, block, fit, year, dropped, mayAct }: { companyId: string; block: Block; fit: Fit; year: number | null; dropped?: Dropped; mayAct: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="inv-item">
      <p><b>{blockName(block)}</b>: {fit.answer}{fit.level && `, ${fit.level}`}</p>
      {block.text ? <blockquote data-box="paper">{block.text}</blockquote> : <p className="muted">The company does not describe it.</p>}
      {fit.note && <p className="muted">{fit.corrected_by ? `Set by ${fit.corrected_by}: ` : ""}{fit.note}</p>}
      {dropped && <p className="inv-note"><Icon name="Alert" />{dropped.corrected_by} had set “{dropped.answer}”{dropped.note && ` (${dropped.note})`}. The text changed since then: answer it again.</p>}
      <div className="inv-line">
        <Source companyId={companyId} place={{ ...block.source, quote: block.text }} />
        {mayAct && block.text && !open && <button type="button" className="secondary" onClick={() => setOpen(true)}><Icon name="Edit" />Correct fit</button>}
      </div>
      {open && <CorrectFit companyId={companyId} fit={fit} year={year} dropped={dropped} onClose={() => setOpen(false)} />}
    </li>
  );
}

/** The evidence of one activity in the right panel: the verdict with its reasons, each check, every quote with its page, the descriptions. */
export function InvolvementTrail({ companyId, activity }: { companyId: string; activity: string }) {
  const o = useInvolvement(companyId).data;
  const me = useMe();
  const [adding, setAdding] = useState(false);
  const a = o?.activities.find((x) => x.activity === activity);
  if (!o || !a) return <p className="muted loading" role="status">Loading…</p>;
  const mayAct = !!me && me.role !== "viewer";
  const dropped = o.dropped_corrections.filter((d) => d.activity === activity);
  const droppedOf = (b: Block) => dropped.filter((d) => b.text && d.kind === b.kind && d.segment === b.segment).at(-1);
  const homeless = dropped.filter((d) => !o.blocks.some((b) => b.text && d.kind === b.kind && d.segment === b.segment)); // any new answer takes their place
  return (
    <div className="inv-trail">
      <p><VerdictText verdict={a.verdict} />{a.confidence && ` · confidence ${a.confidence}`}</p>
      {a.reasons.length > 0 && <ul className="inv-reasons">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {a.evidence_outdated && <p className="inv-note"><Icon name="Outdated" />Evidence is outdated: the definition or the search words changed. Collect it again.</p>}
      {a.confirmed && <p className={a.changed_since_confirmed ? "inv-note" : "muted"}>{a.changed_since_confirmed && <Icon name="Alert" />}{a.changed_since_confirmed ? "Changed since confirmed. " : ""}Confirmed “{VERDICTS[a.confirmed.verdict]}” by {a.confirmed.confirmed_by}, {dateText(a.confirmed.confirmed_at)}.</p>}
      <h3>Checks</h3>
      <Checks o={o} a={a} />
      <h3>Evidence</h3>
      {a.items.length ? <ul className="inv-list">{a.items.map((i) => <EvidenceItem key={i.id} companyId={companyId} item={i} year={o.year} mayAct={mayAct} />)}</ul> : <p className="muted">No passage names this activity.</p>}
      {mayAct && (adding ? <AddEvidence companyId={companyId} activity={activity} year={o.year} onClose={() => setAdding(false)} />
        : <button type="button" className="secondary" onClick={() => setAdding(true)}><Icon name="Add" />Add evidence</button>)}
      <h3>Can it sit in a segment?</h3>
      {homeless.map((d) => <p key={`${d.kind}-${d.segment}-${d.answer}`} className="inv-note"><Icon name="Alert" />{d.corrected_by} had set “{d.answer}” for {blockName(d)}, which is no longer described. Correct the fit of a description below to answer it again.</p>)}
      <ul className="inv-list">
        {a.fits.flatMap((fit) => { const block = o.blocks.find((b) => b.id === fit.block); return block ? [<BlockFit key={fit.block} companyId={companyId} block={block} fit={fit} year={o.year} dropped={droppedOf(block)} mayAct={mayAct} />] : []; })}
      </ul>
    </div>
  );
}

/** Confirm, in the panel's foot: always in view. */
export function ConfirmVerdict({ companyId, activity }: { companyId: string; activity: string }) {
  const o = useInvolvement(companyId).data;
  const me = useMe();
  const a = o?.activities.find((x) => x.activity === activity);
  const confirm = useInvolvementChange(companyId, () => confirmVerdict(companyId, o!, a!));
  if (!o || !a || !me || me.role === "viewer") return null;
  const done = !!a.confirmed && !a.changed_since_confirmed;
  return (
    <div className="inv-foot">
      {/* aria-disabled: once confirmed, the button keeps the focus */}
      <WorkButton disabled={a.evidence_outdated || a.verdict === "no_statement"} aria-disabled={done} onClick={async () => { if (!done) await confirm.mutateAsync(undefined).catch(() => undefined); }}><Icon name="Approve" />{done ? "Confirmed" : "Confirm"}</WorkButton>
      {a.evidence_outdated && <span className="muted">Collect the evidence again first.</span>}
      {confirm.isError && <span className="error-text" role="alert">{apiMessage(confirm.error)}</span>}
    </div>
  );
}
