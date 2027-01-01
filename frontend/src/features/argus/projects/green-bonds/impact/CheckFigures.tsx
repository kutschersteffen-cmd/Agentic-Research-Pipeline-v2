import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../../../api/client";
import { Icon } from "../../../../../components/Icon";
import { LoadError } from "../../../../../components/LoadError";
import { PdfPageView } from "../../../../../components/PdfPageView";
import { errorDetail } from "../../../../../lib/barrier";
import { overlaps } from "../../../../../lib/pageBoxes";
import type { PageBox, Project } from "../../../../../types";
import { useCanEdit } from "../../useCanEdit";
import { isOpen, openOf, pagesToCheck, printedNumber, typedNumber, type PageToCheck } from "./checkPages";
import { impactApi, impactKey, reportUrl, useToCheck, type FigureToCheck } from "./impactApi";
import { listHref, type Chosen } from "./ListPicker";
import { amountText, fieldName, LEVELS, partName, STATEMENTS, TESTS } from "./words";
import { afterwards } from "../../../../../lib/storing";
import { GAP } from "../../../../../lib/gap";

const START_ZOOM = 150; // the number is readable and its column heading still in view
type Seen = { value?: number; wrong?: string };
type Form = "number" | "wrong";

const isQuote = (f: FigureToCheck) => f.field === "report_statement"; // a sentence without a number
const isText = (f: FigureToCheck) => isQuote(f) || f.field in STATEMENTS;
const NO_SPAN = new Set(["re_capacity", "use_of_proceeds", "pool_amount", "project_region"]); // an amount of money or a stock has no years
const TOPICS: Record<string, string> = { money: "What the money finances", effect: "What it achieves", method: "How the issuer calculates", check: "Who checked it", limits: "Limits the report names" };
const project = (f: FigureToCheck) => [f.category && partName(f.category), f.region && partName(f.region), f.label, f.year].filter(Boolean).join(", ");
/** What a row is about. A statement names the figure it belongs to: its category is the ref of that figure, a test or a use of the money. */
function about(f: FigureToCheck, all: FigureToCheck[]): string {
  if (isQuote(f)) return TOPICS[f.category ?? ""];
  if (!isText(f)) return project(f);
  const of = all.find((x) => x.ref === f.category);
  const said = `${STATEMENTS[f.field](f.value_text ?? "")}${f.value === null ? "" : `, ${amountText(f.value)} %`}`;
  const belongs = of ? `${fieldName(of.field)}${project(of) && `, ${project(of)}`}` : f.category ? TESTS[f.category] ?? partName(f.category) : "The whole report";
  return [said, belongs, f.label].filter(Boolean).join(GAP);
}
const whole = (f: FigureToCheck) => (f.whole_project ? "for the whole project" : null);
const span = (f: FigureToCheck) => (NO_SPAN.has(f.field) || isText(f) ? null : f.yearly === false ? "for several years" : "for one year");

/** Another number, or why the figure must not count. */
function SeenForm({ form, figure, busy, onSend, onClose }: { form: Form; figure: FigureToCheck; busy: boolean; onSend: (seen: Seen) => void; onClose: () => void }) {
  const [text, setText] = useState("");
  const value = typedNumber(text);
  const ready = form === "number" ? value !== null : text.trim().length >= 3;
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (ready) onSend(form === "number" ? { value: value! } : { wrong: text.trim() });
  };
  return (
    <form className="gbc-form" onSubmit={send} onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <label className="field-label">{form === "number" ? `Number on the page, in ${figure.unit ?? "its unit"}` : "Why it must not count"}
        <input autoFocus value={text} inputMode={form === "number" ? "decimal" : undefined} onChange={(e) => setText(e.target.value)} />
      </label>
      <button type="submit" disabled={!ready || busy}>Save</button>
      <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
    </form>
  );
}

function FigureRow({ figure, all, picked, form, canEdit, busy, onPick, onForm, onSend }: {
  figure: FigureToCheck; all: FigureToCheck[]; picked: boolean; form: Form | null; canEdit: boolean; busy: boolean;
  onPick: () => void; onForm: (form: Form | null) => void; onSend: (seen: Seen) => void;
}) {
  const facts = [LEVELS[figure.level], span(figure), whole(figure)].filter(Boolean).join(GAP);
  return (
    <li className="gbc-figure" data-picked={picked || undefined}>
      <button type="button" className="gbc-pick" aria-pressed={picked} onClick={onPick}>
        <span><strong>{fieldName(figure.field)}</strong><small className="muted">{about(figure, all)}</small></span>
        <span className="mono gbc-value">{!isText(figure) && <>{figure.value === null ? "–" : amountText(figure.value)} <small>{figure.unit === "pct" ? "%" : figure.unit}</small></>}</span>
      </button>
      {picked && <p className="muted">{facts}{figure.held_part === 0 ? ". Only behind the investor report" : figure.field === "ghg_avoided" && <>. Adds <span className="mono">{amountText(figure.held_part)}</span> t to the portfolio</>}</p>}
      {picked && isText(figure) && <p>“{figure.quote}”</p>}
      {figure.doubt && <p data-need={isOpen(figure) || undefined}>{figure.doubt}</p>}
      {picked && figure.second_look && <p className="muted">{figure.second_look}</p>}
      {figure.confirmed_by && <p className="muted">Confirmed by {figure.confirmed_by}</p>}
      {picked && canEdit && isOpen(figure) && (form
        ? <SeenForm key={form} form={form} figure={figure} busy={busy} onSend={onSend} onClose={() => onForm(null)} />
        : (
          <div className="gbc-actions">
            <button type="button" disabled={busy} onClick={() => onSend({})}><Icon name="Check" />Right <kbd>A</kbd></button>
            {!isText(figure) && <button type="button" className="btn-ghost" disabled={busy} onClick={() => onForm("number")}>Other number <kbd>E</kbd></button>}
            <button type="button" className="btn-ghost" disabled={busy} onClick={() => onForm("wrong")}>{isQuote(figure) ? "Must not be quoted" : "Must not count"} <kbd>R</kbd></button>
          </div>
        ))}
    </li>
  );
}

/** Single letters work while nobody types: J and K go through the figures, A, E and R answer the picked one. */
function useKeys(keys: Record<string, () => void>) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement | null)?.closest?.("input, textarea, select, [contenteditable]");
      const act = e.repeat || e.metaKey || e.ctrlKey || e.altKey || typing ? undefined : keys[e.key.toLowerCase()];
      if (!act) return;
      e.preventDefault();
      act();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });
}

/** The number in the quote that is the figure, when the quote says more than that. */
function numberIn(f: FigureToCheck): string | undefined {
  const number = printedNumber(f.value, f.quote);
  return number && number !== f.quote ? number : undefined;
}

/** Where a figure stands on its page: its number, or the whole quote when the number cannot be told in it. */
async function placeOf(f: FigureToCheck): Promise<PageBox[]> {
  const url = reportUrl(f.document);
  const number = numberIn(f);
  const [quote, printed] = await Promise.all([f.quote, ...(number ? [number] : [])].map((text) => api.documentPageBoxes(url, f.page, text)));
  const inQuote = printed?.boxes.filter((b) => quote.boxes.some((q) => overlaps(q, b))) ?? [];
  return inQuote.length > 0 ? inQuote : quote.boxes;
}

/** Where the figures of a page stand on it, so that a person also sees what nobody read. */
function useMarks(page: PageToCheck, pick: (f: FigureToCheck) => void) {
  const quoted = page.figures.filter((f) => f.has_page && f.quote);
  const found = useQueries({
    queries: quoted.map((f) => ({ queryKey: ["figure-place", f.document, f.page, f.quote, f.value], queryFn: () => placeOf(f), staleTime: Infinity, retry: false })),
  });
  return quoted.map((f, i) => ({ id: f.ref, name: `${fieldName(f.field)}, ${f.value === null ? "no number" : amountText(f.value)}`, boxes: found[i].data ?? [], onPick: () => pick(f) }));
}

/** The list of pages with the picked one opened to its figures, and beside it the page itself. */
function PageCheck({ pages, all, page, href, onDone }: { pages: PageToCheck[]; all: FigureToCheck[]; page: PageToCheck; href: (page: PageToCheck) => string; onDone: () => void }) {
  const queryClient = useQueryClient();
  const canEdit = useCanEdit();
  const [ref, setRef] = useState((openOf(page)[0] ?? page.figures[0]).ref);
  const [form, setForm] = useState<Form | null>(null);
  const [shown, setShown] = useState(page.page);
  const [zoom, setZoom] = useState(START_ZOOM);
  const current = useRef<HTMLAnchorElement>(null);
  useEffect(() => { current.current?.scrollIntoView?.({ block: "nearest" }); }, []); // the parent starts this anew for every page
  const at = Math.max(0, page.figures.findIndex((f) => f.ref === ref));
  const figure = page.figures[at];
  const open = openOf(page);
  const plain = open.filter((f) => !f.doubt); // a doubted figure is answered on its own, never with the others
  const pick = (f: FigureToCheck | undefined) => { if (f) { setRef(f.ref); setForm(null); setShown(page.page); } };
  const marks = useMarks(page, pick);
  const answer = useMutation({
    mutationFn: async ({ figures, seen }: { figures: FigureToCheck[]; seen: Seen }) => { for (const f of figures) await impactApi.check(f.figure_id, seen); },
    onSuccess: (_, { figures }) => {
      const next = open.find((f) => !figures.includes(f));
      if (next) pick(next);
      else onDone();
    },
    onSettled: (_, error) => afterwards(error, queryClient.invalidateQueries({ queryKey: impactKey })),
  });
  const send = (seen: Seen, figures = [figure]) => { if (canEdit && !answer.isPending && figures.every(isOpen)) answer.mutate({ figures, seen }); };
  const ask = (next: Form) => { if (canEdit && isOpen(figure)) setForm(next); };
  useKeys({ j: () => pick(page.figures[at + 1]), k: () => pick(page.figures[at - 1]), a: () => send({}), e: () => { if (!isText(figure)) ask("number"); }, r: () => ask("wrong") });
  return (
    <div className="gbc">
      <nav aria-label="Report pages" className="gbc-list">
        <ul>
          {pages.map((p) => (
            <li key={p.id}>
              <a ref={p === page ? current : undefined} href={href(p)} aria-current={p === page ? "true" : undefined}>
                <span><strong>{p.figures[0].issuer ?? p.figures[0].pool}</strong><small className="muted">Page {p.page}, {openOf(p).length === 0 ? "confirmed" : `${openOf(p).length} open`}</small></span>
                <span className="mono">{p.tonnes > 0 ? `${amountText(p.tonnes)} t` : "–"}</span>
              </a>
              {p === page && (
                <div className="gbc-figures">
                  <ul className="branch" aria-label="Figures of this page">
                    {page.figures.map((f) => (
                      <FigureRow key={f.ref} figure={f} all={all} picked={f.ref === figure.ref} form={form} canEdit={canEdit} busy={answer.isPending} onPick={() => pick(f)} onForm={setForm} onSend={send} />
                    ))}
                  </ul>
                  {canEdit && plain.length > 1 && <button type="button" className="btn-ghost" disabled={answer.isPending} onClick={() => send({}, plain)}><Icon name="Check" />{plain.length === open.length ? `All ${open.length} open figures are right` : `The ${plain.length} figures without a doubt are right`}</button>}
                  {answer.isError && <p className="error-text" role="alert">{errorDetail(answer.error)}</p>}
                </div>
              )}
            </li>
          ))}
        </ul>
      </nav>
      <section aria-label="Page of the report">
        {figure.has_page
          ? <PdfPageView rawUrl={reportUrl(page.document)} page={shown} pages={null} onPage={setShown} zoom={zoom} onZoom={setZoom} mark={(shown === page.page && figure.quote) || undefined} value={shown === page.page ? numberIn(figure) : undefined} others={shown === page.page ? marks.filter((m) => m.id !== figure.ref) : []} />
          : <p className="scr-empty">ARP does not hold this report. {figure.document_url && <a href={`${figure.document_url}#page=${page.page}`} target="_blank" rel="noreferrer">Open page {page.page} at the issuer</a>}</p>}
      </section>
    </div>
  );
}

/** Results → Check figures: the report pages behind the result, those with the most tonnes first. A person compares the figures with the page. */
export function CheckFigures({ project, chosen, asked }: { project: Project; chosen: Chosen; asked: string | null }) {
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const { data, error } = useToCheck(at.portfolio, at.day);
  if (error) return <LoadError what="The figures" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const pages = pagesToCheck(data.figures);
  if (pages.length === 0) return <p className="scr-empty">No figure counts for these holdings yet.</p>;
  const page = pages.find((p) => p.id === asked) ?? pages.find((p) => openOf(p).length > 0) ?? pages[0];
  const href = (p: PageToCheck) => listHref(project, "results", at, { view: "check", page: p.id });
  const next = pages.find((p) => p !== page && openOf(p).length > 0);
  return (
    <>
      <p className="gbi-since">
        <span className="mono">{amountText(data.confirmed)}</span> of <span className="mono">{amountText(data.total)}</span> t a year confirmed. <span className="mono">{pages.filter((p) => openOf(p).length > 0).length}</span> of <span className="mono">{pages.length}</span> pages are open, the ones with the most tonnes come first.
      </p>
      <PageCheck key={page.id} pages={pages} all={data.figures} page={page} href={href} onDone={() => { if (next) window.location.hash = href(next); }} />
    </>
  );
}
