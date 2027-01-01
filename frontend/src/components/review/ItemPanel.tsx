import { OriginalPage } from "../OriginalPage";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { sourceHref } from "../../lib/argusDetail";
import type { PanelSelection } from "../../lib/contextPanel";
import { decodeEntities } from "../../lib/entities";
import { CRITICAL_REVIEW, aroundQuote, isTableText, numberInQuote, passageLines, plainTable, type PassageLine } from "../../lib/reviewRows";
import { ruleSentence } from "../../lib/ruleSentence";
import type { FieldDefinition, ItemContext, ReviewItem } from "../../types";
import { ReportAnswers } from "../ReportAnswers";
import { ValueTrace } from "../TraceLines";
import { FileLink } from "../FileLink";
import { PdfPageView } from "../PdfPageView";
import { Icon } from "../Icon";
import { GAP } from "../../lib/gap";

const ZOOM = { min: 50, max: 200, step: 10, start: 100 };
const two = (n: number | null | undefined) => (typeof n === "number" ? n.toFixed(2) : "—");

/** The id of the Argus flow that started `runId`, else null (also while it is being read or when the list cannot be). */
function useFlowOfRun(runId: string): string | null {
  const [flowId, setFlowId] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setFlowId(null);
    api.listArgusFlows().then((r) => live && setFlowId(r.flows.find((f) => f.run_id === runId)?.flow_id ?? null), () => {});
    return () => {
      live = false;
    };
  }, [runId]);
  return flowId;
}

/** The panel tabs of one review item: its source (a value of an Argus run always has one), its checks and the calls that made it (when
 * the payload names the company and the field). */
export function itemTabs(item: ReviewItem, ctx: ItemContext | undefined, loadFailed: boolean, argusValue: boolean): PanelSelection["tabs"] {
  const key = `${item.run_id}/${item.item_key}`;
  const { company_id: companyId, field_id: fieldId } = item.payload;
  const tabs: PanelSelection["tabs"] = {};
  if (argusValue || (ctx?.evidence ?? []).length > 0) tabs.source = <SourceTab key={key} runId={item.run_id} itemKey={item.item_key} ctx={ctx} />;
  tabs.checks = <ChecksTab key={key} ctx={ctx} error={loadFailed} />;
  if (typeof companyId === "string" && typeof fieldId === "string") tabs.trace = <ValueTrace key={key} runId={item.run_id} companyId={companyId} fieldId={fieldId} />;
  return tabs;
}

/** The panel's Source tab: the quoted passage in its page text, marked, with a stepper over the item's passages and a zoom;
 * a link opens the item's document on a page of its own. */
export function SourceTab({ runId, itemKey, ctx }: { runId: string; itemKey: string; ctx: ItemContext | undefined }) {
  const flowId = useFlowOfRun(runId);
  if (!ctx) return <p className="rv-empty loading" role="status">Loading…</p>;
  return <SourcePane lines={passageLines(ctx)} value={ctx.value?.value} fullHref={flowId && (ctx.evidence ?? []).length > 0 ? sourceHref(flowId, itemKey, runId) : null} />;
}

/** The quote. In one from a table the number is marked apart from its line. */
function Quote({ text, value }: { text: string; value: unknown }) {
  const shown = plainTable(text);
  const number = isTableText(text) ? numberInQuote(shown, value) : null;
  if (!number) return <>{shown}</>;
  const { at, text: written } = number;
  return <>{shown.slice(0, at)}<strong className="rv-mark-value">{written}</strong>{shown.slice(at + written.length)}</>;
}

/** The pane for a list of cited passages: the review item's.
 * It opens on the original page with the quote marked, the only evidence; the text ARP read is a press away, and what is left when no
 * original can be shown. */
function SourcePane({ lines, value, fullHref }: { lines: PassageLine[]; value: unknown; fullHref: string | null }) {
  const [at, setAt] = useState(0);
  const [zoom, setZoom] = useState(ZOOM.start);
  const [pageZoom, setPageZoom] = useState(ZOOM.start);
  const [chosenView, setViewMode] = useState<"passage" | "pdf" | null>(null); // null: nothing pressed yet
  const line = lines[at];
  const docName = line ? (line.evidence.title ?? line.evidence.source_filename ?? line.evidence.doc_id) : "No passage";
  const [pdfPage, setPdfPage] = useState<number>(line?.page ?? 1);
  const rawUrl = line?.evidence.company_id && line?.evidence.source_filename
    ? api.documentRawUrl(line.evidence.company_id, line.evidence.doc_type, line.evidence.source_filename)
    : null;
  // Its pages are drawn here only for a PDF with a known page; anything else finds its own page in the original.
  const paged = !!rawUrl && !!line?.page && /\.pdf$/i.test(line.evidence.source_filename ?? "");
  const [noPages, setNoPages] = useState<string | null>(null); // the document whose pages the server could not show
  const viewMode = chosenView ?? (rawUrl && rawUrl !== noPages ? "pdf" : "passage");
  const [before, after] = line ? aroundQuote(line.evidence) : ["", ""];
  useEffect(() => {
    setPdfPage(line?.page ?? 1);
  }, [at, line?.page]);
  // A page is longer than the pane: scroll the marked quote into view, a third from the top.
  const page = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (viewMode !== "passage") return;
    const box = page.current;
    if (!box) return;
    const toMark = () => {
      const mark = box.querySelector<HTMLElement>(".rv-mark");
      if (mark) box.scrollTop = Math.max(0, mark.offsetTop - box.clientHeight / 3);
    };
    toMark();
    // Dragging the panel rewraps the page: the quote stays where it was.
    const width = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(toMark);
    width?.observe(box);
    return () => width?.disconnect();
  }, [at, zoom, viewMode]);
  const citedPages = lines.filter((l) => l.evidence.doc_id === line?.evidence.doc_id).map((l) => l.page).filter((p): p is number => typeof p === "number" && p > 0);
  return (
    <section className="rv-source" aria-label="Source">
      <div className="rv-source-bar">
        <span className="rv-source-doc" title={docName}>{docName}</span>
        {rawUrl ? (
          <FileLink url={rawUrl} name={docName} open>{paged ? "Open PDF" : "Open file"}</FileLink>
        ) : fullHref ? (
          <a href={fullHref}>Open full document</a>
        ) : null}
      </div>
      <div className="rv-source-bar">
        {rawUrl && (
          <span className="seg" role="group" aria-label="Source view">
            <button type="button" aria-pressed={viewMode === "pdf"} onClick={() => setViewMode("pdf")}>{/\.pdf$/i.test(line?.evidence.source_filename ?? "") ? "Full PDF" : "Original"}</button>
            <button type="button" aria-pressed={viewMode === "passage"} onClick={() => setViewMode("passage")}>Passage</button>
          </span>
        )}
        {viewMode === "passage" && (
          <span className="rv-source-zoom">
            <button type="button" aria-label="Zoom out" disabled={zoom <= ZOOM.min} onClick={() => setZoom(zoom - ZOOM.step)}>−</button>
            <span className="rv-zoom-now" aria-live="polite">{zoom} %</span>
            <button type="button" aria-label="Zoom in" disabled={zoom >= ZOOM.max} onClick={() => setZoom(zoom + ZOOM.step)}>+</button>
          </span>
        )}
      </div>
      {viewMode === "pdf" && rawUrl && !paged ? <OriginalPage key={rawUrl} title={docName} src={rawUrl} quote={line?.evidence.quote} page={line?.page} /> : viewMode === "pdf" && rawUrl ? (
        <PdfPageView
          rawUrl={rawUrl}
          page={pdfPage}
          pages={null}
          onPage={setPdfPage}
          zoom={pageZoom}
          onZoom={setPageZoom}
          fitMark
          mark={pdfPage === line?.page ? line?.evidence.quote : undefined}
          value={(pdfPage === line?.page && numberInQuote(line?.evidence.quote ?? "", value)?.text) || undefined}
          onNoPage={() => pdfPage === line?.page && setNoPages(rawUrl)}
          thumbs={citedPages}
        />
      ) : (
        <>
          {line && <p className="help-text">This is the text ARP read, not the original page.</p>}
          <div ref={page} className="rv-page" role="region" aria-label="Page of the report" tabIndex={0} data-box="paper" style={{ fontSize: `${zoom}%` }}>
            {line ? (
              <p>
                {plainTable(before)}{before.endsWith("\n") && "\n"}
                <mark className="rv-mark"><Quote text={decodeEntities(line.evidence.quote)} value={value} /></mark>
                {plainTable(after)}
              </p>
            ) : (
              <p className="rv-empty">No passage was cited for this value.</p>
            )}
          </div>
        </>
      )}
      {lines.length > 0 && (
        <div className="rv-passages">
          <div className="rv-passages-head">
            <h3>Passages</h3>
            <span className="rv-source-bar">
              <button type="button" aria-label="Previous passage" disabled={at <= 0} onClick={() => setAt(at - 1)}>‹</button>
              <span><span className="rv-step-page">{`p. ${line?.page ?? "—"}${GAP}`}</span>{`${at + 1} / ${lines.length}`}</span>
              <button type="button" aria-label="Next passage" disabled={at >= lines.length - 1} onClick={() => setAt(at + 1)}>›</button>
            </span>
          </div>
          <ul>
            {lines.map((l, i) => (
              <li key={`${l.evidence.doubt ? "doubt/" : ""}${l.evidence.doc_id}/${l.evidence.char_start}`}>
                <button type="button" aria-current={i === at} title={l.chunk ?? undefined} onClick={() => setAt(i)}>
                  <span>p. {l.page ?? "—"}</span>
                  <span className="rv-passage-quote">{l.evidence.doubt && <b>{CRITICAL_REVIEW}: </b>}{plainTable(decodeEntities(l.evidence.quote))}</span>
                  <span>{l.score === null ? "" : l.score.toFixed(2)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** Change: type the value that is right, confirm it. `unit`: the stored one, which can differ from the unit the table shows. */
function OverrideForm({ unit, onConfirm, onCancel }: { unit: string | null; onConfirm: (value: string) => void; onCancel: () => void }) {
  const [typed, setTyped] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (typed.trim()) onConfirm(typed.trim());
  };
  return (
    <form className="rv-override" onSubmit={submit}>
      <label htmlFor="rv-corrected">Corrected value</label>
      {unit && <span id="rv-corrected-unit" className="rv-unit">{unit}</span>}
      <input id="rv-corrected" aria-describedby={unit ? "rv-corrected-unit" : undefined} autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onCancel()} />
      <button type="submit" disabled={!typed.trim()}><Icon name="Approve" />Confirm</button>
      <button type="button" className="rv-ghost" onClick={onCancel}>Cancel</button>
    </form>
  );
}

/** The panel head's controls for a value of an Argus run: a note that travels with the decision, Approve, Change, Reject.
 * The note is typed here and read by `onNote`'s owner when the decision is made, so typing never re-publishes the panel. */
export function ItemHead({ overriding, unit, finding, ready, busy, error, loadFailed, onNote, onDecide, onOpenOverride, onOverride, onCloseOverride }: {
  overriding: boolean;
  /** The stored unit of the value, which a correction is typed in. */
  unit: string | null;
  /** What the critical review says is wrong with it. */
  finding: string | null;
  /** The context is loaded and no decision is in flight. */
  ready: boolean;
  busy: boolean;
  error: string | null;
  loadFailed: boolean;
  onNote: (text: string) => void;
  onDecide: (decision: "approve" | "reject") => void;
  onOpenOverride: () => void;
  onOverride: (value: string) => void;
  onCloseOverride: () => void;
}) {
  const [note, setNote] = useState("");
  return (
    <div className="rv-head-controls" data-box="decision">
      {finding && <section className="rv-finding" aria-label={CRITICAL_REVIEW}><h3>{CRITICAL_REVIEW}</h3><p>{finding}</p></section>}
      <label className="rv-note">Note (optional)
        <textarea maxLength={1000} rows={1} value={note} onChange={(e) => { setNote(e.target.value); onNote(e.target.value); }} />
      </label>
      <div className="rv-actions">
        <button type="button" disabled={!ready} aria-busy={busy} onClick={() => onDecide("approve")}><Icon name="Approve" />Approve</button>
        <button type="button" className="rv-ghost" disabled={!ready} onClick={onOpenOverride}>Change</button>
        <button type="button" className="rv-ghost rv-reject" disabled={!ready} aria-busy={busy} onClick={() => onDecide("reject")}><Icon name="Reject" />Reject</button>
      </div>
      {overriding && <OverrideForm unit={unit} onConfirm={onOverride} onCancel={onCloseOverride} />}
      {error && <p className="rv-error" role="alert">{error}</p>}
      {loadFailed && <p className="rv-error" role="alert">Could not load this item.</p>}
    </div>
  );
}

/** The panel's Checks tab: the field's definition, the checks that failed, what the report said to a rule's questions, the confidence and the decisions so far. */
function ChecksTab({ ctx, error }: { ctx: ItemContext | undefined; error: boolean }) {
  if (error) return <p className="rv-error ctx-empty" role="alert">Could not load this item.</p>;
  if (!ctx) return <p className="rv-empty loading" role="status">Loading…</p>;
  const c = ctx.confidence;
  const failed = ctx.failed_checks ?? [];
  const decisions = ctx.decisions ?? [];
  // Two rules that ask the same get the same answer.
  const answers = [...new Map((ctx.value?.checks ?? []).flatMap((check) => check.answers ?? []).map((a) => [a.question, a])).values()];
  return (
    <div className="rv-checks">
      <FieldCard ctx={ctx} />
      {failed.length > 0 && (
        <section aria-label="Failed checks">
          <h3>Failed checks</h3>
          <ul>{failed.map((f) => <li key={f.check_id ?? f.plain}>{f.plain}</li>)}</ul>
        </section>
      )}
      {answers.length > 0 && (
        <section aria-label="Questions to the report">
          <h3>Questions to the report</h3>
          <ReportAnswers answers={answers} />
        </section>
      )}
      {c && (
        <section aria-label="Confidence">
          <h3>Confidence</h3>
          <p className="mono">final {two(c.final)}{GAP}extractor {two(c.extractor)}{GAP}verifier {two(c.verifier)}{GAP}auto-accept {two(c.auto_accept_min)}</p>
        </section>
      )}
      {decisions.length > 0 && (
        <section aria-label="Decisions">
          <h3>Decisions</h3>
          <ul>
            {decisions.map((d, i) => (
              <li key={i} className="mono">{d.decision}{GAP}{d.role ?? "—"}{GAP}{new Date(d.decided_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** What the field means, how it is read, the rules on its value. */
function FieldCard({ ctx }: { ctx: ItemContext }) {
  const def = ctx.field_definition as (Partial<FieldDefinition> & { name?: string }) | null | undefined;
  if (!def) return null;
  // A rule is normally an object; a plain sentence is shown as it is, anything else is left out.
  const rules = (def.rules ?? []).flatMap((r) => (typeof r === "string" ? [r] : r && typeof r === "object" ? [ruleSentence(r, def.field_id ?? "", [def as FieldDefinition])] : []));
  return (
    <section className="rv-field" aria-label="Field definition">
      <h3>{def.name} <span>{def.field_id}{def.unit && `, ${def.unit}`}</span></h3>
      <dl>
        {def.description && <><dt>Definition</dt><dd>{def.description}</dd></>}
        {def.extraction_instructions && <><dt>Instruction</dt><dd>{def.extraction_instructions}</dd></>}
        {rules.length > 0 && <><dt>Rules</dt><dd>{rules.join(GAP)}</dd></>}
      </dl>
    </section>
  );
}
