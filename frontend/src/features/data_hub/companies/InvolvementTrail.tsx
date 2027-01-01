import { useState, type FormEvent, type ReactNode } from "react";
import { EvidenceRow } from "../../../components/EvidencePane";
import { Icon } from "../../../components/Icon";
import { WorkButton } from "../../../components/WorkButton";
import { Select } from "../../../components/ui/Select";
import { apiMessage } from "../../../lib/apiError";
import type { IconName } from "../../../lib/icons";
import { librarySrc } from "../../../lib/originals";
import { useMe } from "../../../lib/reviewer";
import { dateText } from "../../../lib/runs";
import type { S } from "../../../types";
import { plural } from "./company360";
import { useLedgerTab } from "./companyQueries";
import { cellOf, CELLS, isUnsettled, segmentsOf, shareOf, shareText, type Cell } from "./involvementMap";
import { addItem, blockName, confirmVerdict, correctFit, pct, rejectItem, useDocumentTitle, useInvolvement, useInvolvementChange, useRules, VERDICTS, type ActivityVerdict, type Block, type Dropped, type Item, type Overview, type Rules } from "./involvement";
import { valueText, webUrl } from "./ledgerFormat";
import { SearchedDocuments } from "./SearchedDocuments";
import { VerdictText } from "./VerdictText";
import "./companyPanel.css";
import "./involvement.css";
import { GAP } from "../../../lib/gap";

type Place = Pick<Item, "doc_id" | "doc_year" | "page" | "quote"> & { url?: string | null };
const MAX_QUOTE = 4000; // as much as the server looks for
type Fit = ActivityVerdict["fits"][number];

const EFFECT: Record<Item["effect"], string> = { for: "For involvement", against: "Against involvement", open: "Open", neutral: "Neutral" };
const EFFECTS = (Object.keys(EFFECT) as Item["effect"][]).map((value) => ({ value, label: EFFECT[value] }));
const ANSWERS = (["stated", "denied", "possible", "unlikely"] as const).map((value) => ({ value, label: value }));

/** Where a text stands: its original page with the text marked, under the name of the document or the web page. */
function Source({ companyId, place, open }: { companyId: string; place: Place; open: boolean }) {
  const title = useDocumentTitle(companyId)(place);
  const src = librarySrc(place.doc_id) ?? webUrl(place.url);
  return <EvidenceRow open={open || !src} source={{ title: title ?? src?.replace(/^https?:\/\//, "") ?? "Source not stored", src, page: place.page, quote: place.quote?.slice(0, MAX_QUOTE) ?? "" }} />;
}

/** The form took the place of the button that opened it, so its first field takes the focus. */
const focusFirst = (form: HTMLFormElement | null) => form?.querySelector<HTMLElement>("button, input, textarea")?.focus();

type Mark = "for" | "against" | "open";
const MARKS: Record<Mark, string> = { for: "Sign of involvement", against: "Speaks against involvement", open: "Open" };

/** The mark of a step that speaks against involvement, unless what it reads is no longer up to date. */
const against = (a: ActivityVerdict): Mark => (a.evidence_outdated ? "open" : "against");

/** One step from the report to the verdict: its result, who made it, and the evidence. */
function Step({ mark, title, icon, by, children }: { mark?: Mark; title: string; icon: IconName; by: string; children: ReactNode }) {
  return (
    <li className="inv-step">
      {mark && <span className="inv-mark" data-mark={mark} role="img" aria-label={MARKS[mark]} />}
      <h3>{title}</h3>
      <p className="inv-by"><Icon name={icon} />{by}</p>
      {children}
    </li>
  );
}

function EvidenceItem({ companyId, item, year, mayAct, open = false }: { companyId: string; item: Item; year: number | null; mayAct: boolean; open?: boolean }) {
  const reject = useInvolvementChange(companyId, () => rejectItem(companyId, year, item.id, !item.rejected_by));
  const share = item.share_high_pct ?? item.share_low_pct;
  return (
    <li className="inv-item" data-rejected={!!item.rejected_by || undefined}>
      <p><b>{EFFECT[item.effect]}</b>{share !== null && `, ${pct(share)} of revenue`}{item.rejected_by && <span className="muted">{GAP}rejected by {item.rejected_by}</span>}{item.added_by && <span className="muted">{GAP}added by {item.added_by}</span>}</p>
      <Source companyId={companyId} place={item} open={open} />
      {item.note && <p className="muted">{item.note}</p>}
      <div className="inv-line">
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

/** One description with what the model or a person says about the activity in it. */
function Description({ companyId, block, fit, year, dropped, mayAct, open: shown }: { companyId: string; block: Block; fit?: Fit; year: number | null; dropped?: Dropped; mayAct: boolean; open: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="inv-item">
      <p><b>{blockName(block)}</b></p>
      {!block.text && <p className="muted">The company does not describe it.</p>}
      <Source key={String(shown)} companyId={companyId} place={{ ...block.source, quote: block.text }} open={shown} />
      {fit?.note && <p className="muted">{fit.corrected_by ? `Set by ${fit.corrected_by}: ` : ""}{fit.note}</p>}
      <div className="inv-line">
        {mayAct && block.text && fit && !open && <button type="button" className="secondary" onClick={() => setOpen(true)}><Icon name="Edit" />Correct fit</button>}
      </div>
      {open && fit && <CorrectFit companyId={companyId} fit={fit} year={year} dropped={dropped} onClose={() => setOpen(false)} />}
    </li>
  );
}

type StepProps = { companyId: string; company: string; o: Overview; a: ActivityVerdict; rules: Rules; mayAct: boolean };

function OwnWords({ companyId, company, o, a, mayAct }: StepProps) {
  const [adding, setAdding] = useState(false);
  const items = a.items.filter((i) => i.effect !== "neutral");
  const counts = (effect: Item["effect"]) => items.some((i) => i.effect === effect && !i.rejected_by);
  const [mark, title]: [Mark, string] = counts("for") ? ["for", "The report shows sales"] : a.denial_counts ? [against(a), "The company denies it"]
    : a.denial_reasons.length ? ["open", "A denial that does not count"] : counts("open") ? ["open", "Passages to check"] : ["open", "No statement by the company"];
  return (
    <Step mark={mark} title={title} icon="Report" by={`Published by ${company}`}>
      {a.denial_reasons.length > 0 && <p className="muted">{a.denial_reasons.join(" ")}</p>}
      {items.length > 0 && <ul className="inv-list">{items.map((i, n) => <EvidenceItem key={i.id} companyId={companyId} item={i} year={o.year} mayAct={mayAct} open={n === 0} />)}</ul>}
      {mayAct && (adding ? <AddEvidence companyId={companyId} activity={a.activity} year={o.year} onClose={() => setAdding(false)} />
        : <button type="button" className="secondary" onClick={() => setAdding(true)}><Icon name="Add" />Add evidence</button>)}
    </Step>
  );
}

/** The title of step 2: the first that applies. */
function roomOf(cells: Cell[], judged: boolean): [Mark, string] {
  const some = (...kinds: Cell[]) => cells.filter((c) => kinds.includes(c)).length;
  const of = (n: number) => `${n} of ${cells.length} descriptions`;
  if (!judged) return ["open", "No description to judge"];
  if (some("sold")) return ["for", `${of(some("sold"))} name it as sold`];
  if (some("possible")) return ["open", `${of(some("possible"))} could contain it`];
  if (some("undescribed", "unjudged")) return ["open", `${of(some("undescribed", "unjudged"))} not judged`];
  return ["against", "No description has room for it"];
}

function Room({ companyId, o, a, rules, mayAct }: StepProps) {
  const [reads, setReads] = useState(false); // the pages load once the descriptions are asked for
  const dropped = o.dropped_corrections.filter((d) => d.activity === a.activity);
  const isOf = (b: Block) => (d: Dropped) => !!b.text && d.kind === b.kind && d.segment === b.segment;
  const homeless = dropped.filter((d) => !o.blocks.some((b) => isOf(b)(d))); // any new answer takes their place
  const rows = [...segmentsOf(o), ...o.blocks.filter((b) => b.kind === "profile")].map((block) => {
    const fit = a.fits.find((f) => f.block === block.id);
    return { block, fit, cell: cellOf(o, a, block, rules), counts: block.kind === "segment" || rules.use_profile, dropped: dropped.filter(isOf(block)).at(-1) };
  });
  const counted = rows.filter((r) => r.counts);
  const [mark, title] = roomOf(counted.map((r) => r.cell), counted.some((r) => r.block.text && r.fit));
  const unsettled = a.evidence_outdated || dropped.some((d) => isUnsettled(d, a));
  return (
    <Step mark={mark === "against" && unsettled ? "open" : mark} title={title} icon="Research" by="Read by an AI model from the descriptions">
      {homeless.map((d) => <p key={`${d.kind}-${d.segment}-${d.answer}`} className="inv-note"><Icon name="Alert" />{d.corrected_by} had set “{d.answer}” for {blockName(d)}, which is no longer described. Correct the fit of a description below to answer it again.</p>)}
      <ul className="inv-rows">
        {rows.map(({ block, fit, cell, counts, dropped: d }) => (
          <li key={block.id}>
            <span className="inv-cell" data-cell={cell} aria-hidden="true" /><span>{block.kind === "profile" ? "Company profile" : block.segment ?? "Segment without a name"}</span>
            <span className="muted">{counts ? `${CELLS[cell]}${(cell === "none" || cell === "possible") && fit?.level ? `, ${fit.level}` : ""}` : "not used by the rules"}</span>
            {d && <p className="inv-note"><Icon name="Alert" />{d.corrected_by} had set “{d.answer}”{d.note && ` (${d.note})`}. The text changed since then: answer it again.</p>}
          </li>
        ))}
      </ul>
      {rows.length > 0 && (
        <details className="inv-more" onToggle={(e) => setReads(e.currentTarget.open)}>
          <summary>Show the descriptions</summary>
          <ul className="inv-list">{rows.map((r, n) => <Description key={r.block.id} companyId={companyId} block={r.block} fit={r.fit} year={o.year} dropped={r.dropped} mayAct={mayAct} open={reads && n === 0} />)}</ul>
        </details>
      )}
    </Step>
  );
}

/** Group revenue as one bar: a part per described segment, and hatched what no description explains. */
function RevenueBar({ o }: { o: Overview }) {
  const other = (s: Block) => o.blocks.filter((b) => b.kind === "other" && b.segment === s.segment).reduce((sum, b) => sum + (shareOf(b, o.group_revenue) ?? 0), 0); // inside the segment, but not explained
  const described = segmentsOf(o).filter((s) => s.text).map((s) => ({ name: s.segment ?? "Segment without a name", share: (shareOf(s, o.group_revenue) ?? 0) - other(s) })).filter((p) => p.share > 0);
  const sum = described.reduce((total, p) => total + p.share, 0);
  const rest = o.unexplained_pct ?? Math.max(0, 100 - sum);
  const fits = Math.min(1, (100 - rest) / sum); // sales between segments make them larger than the group: shown in proportion
  const parts = described.map((p) => ({ ...p, share: p.share * fits }));
  const all = rest > 0 ? [...parts, { name: "not explained", share: rest }] : parts;
  return (
    <div className="inv-stack" role="img" aria-label={`Revenue: ${all.map((p) => `${p.name} ${shareText(p.share)}`).join(", ")}`}>
      {all.map((p, n) => <i key={n} data-rest={n === parts.length || undefined} title={`${p.name}: ${shareText(p.share)}`} style={{ flexGrow: p.share }} />)}
    </div>
  );
}

function Revenue({ o, rules }: StepProps) {
  const share = o.unexplained_pct;
  const group = o.group_revenue;
  const [mark, title]: [Mark, string] = share === null ? ["open", "The unexplained share is not known"] : share > rules.max_unexplained_pct ? ["open", "Part of the revenue is not explained"]
    : ["against", share === 0 ? "All revenue is explained" : "Almost all revenue is explained"];
  const total = group && (group.unit ? valueText(group.value / 1e6, `${group.unit} million`) : valueText(group.value, null));
  return (
    <Step mark={mark} title={title} icon="Calculation" by="Calculated from the segment note">
      {group && group.value > 0 && <RevenueBar o={o} />}
      <p className="muted">{share === null ? "An amount is missing or in another currency." : `${pct(share)} of ${total ?? "revenue"} is not explained.`} The rule allows {rules.max_unexplained_pct} %.</p>
    </Step>
  );
}

const SORTS = [["sells", "show sales"], ["denied", "deny it"], ["own_use", "own use"], ["mention", "only a mention"], ["unsorted", "not sorted"]] as const;

function WordSearch({ companyId, o, a, mayAct }: StepProps) {
  const { search } = a;
  if (!search) return <Step mark="open" title="Not searched yet" icon="Source" by="Word search">{null}</Step>;
  const rejected = a.items.filter((i) => i.kind === "passage" && i.rejected_by).length;
  const neutral = a.items.filter((i) => i.effect === "neutral");
  const sale = a.items.some((i) => i.effect === "for" && !i.rejected_by && (i.kind === "passage" || search.sorts.sells > 0));
  const mark: Mark = sale ? "for" : search.search_complete && search.uncleared === 0 ? against(a) : "open";
  const title = !search.documents ? "Not searched yet" : search.passages ? `${plural(search.passages, "passage")} found` : search.search_complete ? "The words do not appear" : "Not fully searched";
  const sorted = SORTS.filter(([sort]) => search.sorts[sort]).map(([sort, words]) => `${search.sorts[sort]} ${words}`).join(", ");
  const text = [sorted && `${sorted}.`, !search.search_complete && "Not every passage was read.", rejected > 0 && `${rejected} rejected by a person.`].filter(Boolean).join(" ");
  return (
    <Step mark={mark} title={title} icon="Source" by={`Word search in ${plural(search.documents, "document")}`}>
      {text && <p className="muted">{text}</p>}
      <SearchedDocuments documents={o.documents} />
      <details className="inv-more">
        <summary>Search words and passages</summary>
        <p className="muted">{search.words.join(", ")}</p>
        {neutral.length > 0 && <ul className="inv-list">{neutral.map((i) => <EvidenceItem key={i.id} companyId={companyId} item={i} year={o.year} mayAct={mayAct} />)}</ul>}
      </details>
    </Step>
  );
}

function Result({ o, a, rules }: StepProps) {
  const definition = rules.activities.find((x) => x.id === a.activity)?.definition;
  return (
    <Step title="The rule's result" icon="Rule" by={`Decided by fixed rules, version ${o.rules_version}`}>
      <p><VerdictText verdict={a.verdict} /></p>
      {a.reasons.length > 0 && <ul className="inv-reasons">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {definition && <details className="inv-more"><summary>What counts as {a.name.toLowerCase()}?</summary><p className="muted">{definition}</p></details>}
    </Step>
  );
}

/** What the search adds to a derived verdict: never more than it can show. */
function derivedText({ search, denial_reasons }: ActivityVerdict, company: string): string {
  const start = denial_reasons.length ? `${company} denies it, but that denial does not count.` : `${company} does not say it outright.`;
  if (search?.search_complete && !search.sorts.sells && !search.sorts.unsorted) return `${start} Its revenue is explained, no description has room for it, and the search found no sale.`;
  const found = !search?.search_complete ? "The search was not complete." : search.uncleared === 0 ? "A person rejected what the search found."
    : search.sorts.sells ? "The search found sales that do not count, see step 4." : "The search found older passages that were not read.";
  return `${start} Its revenue is explained and no description has room for it. ${found}`;
}

/** Why the verdict is what it is, in short. */
function whyOf(a: ActivityVerdict, company: string, rules: Rules): string {
  switch (a.verdict) {
    case "involved": return `${company} earns revenue from it, see the red steps below.`;
    case "not_involved_stated": return `${company} says in its report that it does not do this.`;
    case "not_involved_derived": return derivedText(a, company);
    case "no_statement": return "No evidence was collected for this activity.";
    case "limited": return a.items.some((i) => i.effect === "for" && !i.rejected_by) ? `The report shows sales, but not above the limit of ${rules.involved_above_pct} %.` : `Nothing proves that ${company} does this, but it cannot be ruled out yet.`;
  }
}

/** The evidence of one activity in the right panel: the verdict, then five steps from the report to it (spec involvement-evidence-map). */
export function InvolvementTrail({ companyId, company, activity }: { companyId: string; company: string; activity: string }) {
  const o = useInvolvement(companyId).data;
  const { data: rules, error } = useRules();
  const me = useMe();
  const a = o?.activities.find((x) => x.activity === activity);
  if (error && !rules) return <p className="error-text" role="alert">The rules could not be loaded: {apiMessage(error)}</p>;
  if (!o || !a || !rules) return <p className="muted loading" role="status">Loading…</p>;
  const step = { companyId, company, o, a, rules, mayAct: !!me && me.role !== "viewer" };
  return (
    <div className="inv-trail">
      <div>
        <p className="inv-verdict"><VerdictText verdict={a.verdict} /></p>
        <p className="muted">{whyOf(a, company, rules)}{a.confidence && ` Confidence: ${a.confidence}.`}</p>
      </div>
      {a.evidence_outdated && <p className="inv-note"><Icon name="Outdated" />Evidence is outdated: the definition or the search words changed. Collect it again.</p>}
      {a.confirmed && <p className={a.changed_since_confirmed ? "inv-note" : "muted"}>{a.changed_since_confirmed && <Icon name="Alert" />}{a.changed_since_confirmed ? "Changed since confirmed. " : ""}Confirmed “{VERDICTS[a.confirmed.verdict]}” by {a.confirmed.confirmed_by}, {dateText(a.confirmed.confirmed_at)}.</p>}
      <ol className="inv-steps"><OwnWords {...step} /><Room {...step} /><Revenue {...step} /><WordSearch {...step} /><Result {...step} /></ol>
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
