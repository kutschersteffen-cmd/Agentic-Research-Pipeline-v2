import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import { decodeEntities } from "../lib/entities";
import { ZOOM } from "../lib/pageZoom";
import { gateLine, markQuotes, markText, pageLabel, retrievalLine, scoreText, scoresMissing, startPages } from "../lib/walkthrough";
import type { Walkthrough, WalkthroughPassage } from "../types";
import { PdfPageView } from "./PdfPageView";

/** Find evidence: how the passages were ranked, the passages with their scores, and the ones just below the cut. */
export function Evidence({ w, quotes }: { w: Walkthrough; quotes: string[] }) {
  const near = w.near_misses ?? [];
  const dropped = w.gate_dropped ?? [];
  const [open, setOpen] = useState<string | null>(null); // the one passage whose page is shown, as "<list>:<rank>"
  const all = [...w.passages, ...dropped, ...near];
  // Only the listed passages mark the citations in their text; every page view boxes the citation the passage holds.
  const item = (list: string, p: WalkthroughPassage, q: string[]) => (
    <PassageItem key={`${list}${p.rank}`} p={p} quotes={q} citations={quotes} all={all} open={open === `${list}:${p.rank}`} onToggle={() => setOpen(open === `${list}:${p.rank}` ? null : `${list}:${p.rank}`)} />
  );
  return (
    <>
      {w.retrieval && retrievalLine(w.retrieval) && <p className="wt-line mono wt-scores">{retrievalLine(w.retrieval)}</p>}
      {gateLine(w.retrieval?.gate) && <p className="wt-line mono wt-scores">{gateLine(w.retrieval?.gate)}</p>}
      {scoresMissing(w) && <p className="wt-line muted">Scores were not recorded for this run.</p>}
      <Passages passages={w.passages} render={(p) => item("p", p, quotes)} />
      {dropped.length > 0 && (
        <details className="wt-near">
          <summary>Dropped by the gate ({dropped.length})</summary>
          <ol className="wt-passages">{dropped.map((p) => item("g", p, []))}</ol>
        </details>
      )}
      {near.length > 0 && (
        <details className="wt-near">
          <summary>Just missed ({near.length})</summary>
          <ol className="wt-passages">{near.map((p) => item("n", p, []))}</ol>
        </details>
      )}
    </>
  );
}

/** A passage: "p. 2 · <rank · title · section · characters · scores>", its text, and for a PDF a button that opens the page below the line. */
function PassageItem({ p, quotes, citations, all, open, onToggle }: { p: WalkthroughPassage; quotes: string[]; citations: string[]; all: WalkthroughPassage[]; open: boolean; onToggle: () => void }) {
  const scores = scoreText(p.scores);
  const pages = pageLabel(p);
  return (
    <li>
      <p className="wt-line mono wt-scores">
        {pages && `${pages} · `}{p.rank} · {p.doc_title ?? p.doc_id} · {p.section ?? "no section"} · characters {p.char_start.toLocaleString("en-US")}–{p.char_end.toLocaleString("en-US")}
        {scores && ` · ${scores}`}
      </p>
      {p.pdf && p.page_start != null && (
        <button type="button" className="link-button" aria-expanded={open} onClick={onToggle}>Show page</button>
      )}
      {open && p.pdf && p.page_start != null && <PassagePage p={p} pdf={p.pdf} thumbs={startPages(all, p.doc_id)} mark={p.text == null ? undefined : markText(decodeEntities(p.text), citations.map(decodeEntities))} />}
      {p.text == null ? (
        <p className="wt-line muted">Text not available</p>
      ) : (
        <blockquote className="wt-passage">
          {markQuotes(decodeEntities(p.text), quotes.map(decodeEntities)).map((x, i) => (x.mark ? <mark key={i}>{x.text}</mark> : <span key={i}>{x.text}</span>))}
        </blockquote>
      )}
    </li>
  );
}

/** The PDF page of a passage, opened on its first page; the page and the zoom are this viewer's own. */
function PassagePage({ p, pdf, thumbs, mark }: { p: WalkthroughPassage; pdf: NonNullable<WalkthroughPassage["pdf"]>; thumbs: number[]; mark?: string }) {
  const [page, setPage] = useState(p.page_start as number);
  const [zoom, setZoom] = useState<number>(ZOOM.start);
  return (
    <PdfPageView rawUrl={api.documentRawUrl(pdf.company_id, pdf.doc_type, pdf.filename)} page={page} pages={pdf.pages} onPage={setPage} zoom={zoom} onZoom={setZoom} mark={mark} thumbs={thumbs} />
  );
}

function Passages({ passages, render }: { passages: WalkthroughPassage[]; render: (p: WalkthroughPassage) => ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ol className="wt-passages">{(all ? passages : passages.slice(0, 2)).map(render)}</ol>
      {!all && passages.length > 2 && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>Show the other {passages.length - 2} passages</button>
      )}
    </>
  );
}
