import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { FieldCard, ItemPanel } from "../components/review/ItemPanel";
import { announce } from "../lib/announce";
import { plainKey } from "../lib/keys";
import { ARGUS_RUN_TYPES, label as runLabel } from "../lib/argusStart";
import { useRuns } from "../lib/hubData";
import { queryKeys } from "../lib/queryClient";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { neighbour } from "../lib/rowFocus";
import { OPEN_ONLY, itemsFor, reviewRow, type ReviewPill, type ReviewRow } from "../lib/reviewRows";
import { itemTitle } from "../lib/itemTitle";
import type { ItemDecisionBody, ReviewItem } from "../types";

const itemKeyOf = (i: ReviewItem) => `${i.run_id}/${i.item_key}`;
const argusItems = (items: ReviewItem[]) => items.filter((i) => ARGUS_RUN_TYPES.includes(i.run_type));
const PILLS: [ReviewPill, string][] = [["needs", "Needs you"], ["disagrees", "Verifier disagrees"], ["failed", "Failed"]];

/** #/argus/review[/<run id>[/<item key>]]: the open values of a run (or of every Argus run), one table, one item decided at a time. */
export function ArgusReview({ runId, itemKey }: { runId: string | null; itemKey: string | null }) {
  const { runs } = useRuns();
  const [pill, setPill] = useState<ReviewPill>("needs");
  const [picked, setPicked] = useState<string | null>(itemKey ? `${runId}/${itemKey}` : null);
  const [done, setDone] = useState<Set<string>>(new Set());
  const [overriding, setOverriding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [quickOnly, setQuickOnly] = useState(false);
  const table = useRef<HTMLDivElement>(null);
  const focusChosen = useRef(false);
  const focusedOnLoad = useRef(false);

  // Without a run id: the review items every screen shares, filtered here. With one: that run's own list.
  const shared = useQuery({ ...reviewItemsQuery, enabled: !runId, select: argusItems });
  const own = useQuery({ queryKey: [...queryKeys.reviewItems, "argus", runId], queryFn: () => api.listReviewItems(runId!).then((r) => r.items), enabled: !!runId });
  const list = runId ? own : shared;
  // Newest run first when there is no run id.
  const created = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, r.created_at])), [runs]);
  const open = useMemo(
    () => (list.data ?? []).filter((i) => !done.has(itemKeyOf(i))).sort((a, b) => (created.get(b.run_id) ?? "").localeCompare(created.get(a.run_id) ?? "")),
    [list.data, done, created],
  );
  // Ask ARP's sentence about the run's open values, asked again after each decision (spec argus-assist-review item 14).
  const assist = useQuery({
    queryKey: ["argus", "run-assist", runId, done.size],
    queryFn: () => api.runAssist(runId!),
    enabled: !!runId,
    placeholderData: keepPreviousData,
  });
  const card = assist.isError || (assist.data?.issues ?? 0) <= 0 ? null : assist.data!;
  const quickKeys = useMemo(() => (quickOnly && card ? new Set(card.quick_keys) : null), [quickOnly, card]);
  const rows: ReviewRow[] = useMemo(
    () => itemsFor(open, pill).filter((i) => !quickKeys || quickKeys.has(i.item_key)).map(reviewRow),
    [open, pill, quickKeys],
  );
  const at = Math.max(0, rows.findIndex((r) => r.key === picked));
  const chosen = rows[at] ?? null;
  const chosenKey = chosen?.key;

  const context = useQuery({
    queryKey: ["review", "context", chosen?.item.run_id, chosen?.key],
    queryFn: () => api.getItemContext(chosen!.item.run_id, chosen!.item.item_key),
    enabled: !!chosen,
  });
  const ctx = context.data;
  const openOnly = !!chosen && OPEN_ONLY.includes(chosen.item.kind);
  const canDecide = !!chosen && !!ctx && !busy && !openOnly;

  function choose(to: number) {
    const next = rows[Math.min(Math.max(to, 0), rows.length - 1)];
    if (!next) return;
    setPicked(next.key);
    setOverriding(false);
    setError(null);
  }

  async function decide(decision: ItemDecisionBody["decision"], extra: Partial<ItemDecisionBody> = {}) {
    if (!chosen || !ctx || busy) return;
    setBusy(true);
    setError(null);
    const evidence = ctx.evidence?.[0];
    const body: ItemDecisionBody = {
      decision, reason_code: decision === "approve" ? "confirmed" : "other", corrected_value: null, correction_citation: null, comment: note.trim() || null, context_etag: ctx.etag, ...extra,
    };
    if (decision === "correct" && evidence) body.correction_citation = { doc_id: evidence.doc_id, doc_type: evidence.doc_type, quote: evidence.quote };
    try {
      await api.decideItem(chosen.item.run_id, chosen.item.item_key, body);
      announce(`${{ approve: "Approved", reject: "Rejected", correct: "Corrected", escalate: "Escalated" }[decision]}: ${itemTitle(chosen.item)}`);
      const next = neighbour(rows, at);
      setDone((d) => new Set(d).add(chosen.key));
      setPicked(next?.key ?? null);
      setOverriding(false);
      focusChosen.current = !!next;
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // The note belongs to the chosen item: another item, whatever way it was chosen, starts empty.
  useEffect(() => setNote(""), [chosenKey]);

  // The chosen row takes focus after a key move or a decision, and once on load when nothing else has focus.
  useEffect(() => {
    if (!chosenKey) return;
    const onLoad = !focusedOnLoad.current && (!document.activeElement || document.activeElement === document.body);
    focusedOnLoad.current = true;
    if (focusChosen.current || onLoad) table.current?.querySelector<HTMLElement>('.rv-row[aria-current="true"]')?.focus();
    focusChosen.current = false;
  }, [chosenKey]);

  // In the queue only: ↓ ↑ or J K choose, A approves, R rejects, E opens Override.
  function onQueueKey(e: KeyboardEvent<HTMLDivElement>) {
    if (!plainKey(e.nativeEvent)) return;
    const k = e.key.toLowerCase();
    if (["arrowdown", "arrowup", "j", "k"].includes(k)) {
      e.preventDefault();
      const to = at + (k === "arrowdown" || k === "j" ? 1 : -1);
      focusChosen.current = rows[Math.min(Math.max(to, 0), rows.length - 1)]?.key !== chosenKey;
      choose(to);
    } else if (!canDecide) return;
    else if (k === "a") void decide("approve");
    else if (k === "r") void decide("reject");
    else if (k === "e") setOverriding(true);
  }

  const run = runId ? (runs ?? []).find((r) => r.run_id === runId) : null;
  const count = (p: ReviewPill) => itemsFor(open, p).length;

  return (
    <section className="rv" aria-label="Review">
      <header className="rv-head">
        <h1>Review {runId && <span>/ <b>{runId}</b>{run && ` · ${runLabel(run)}`}</span>}</h1>
        <p className="rv-need">{open.length} need you</p>
      </header>
      <div className="rv-body">
        <div className="rv-main">
          {card && (
            <section className="card rv-ask" aria-label="Ask ARP">
              <p>{card.message}</p>
              <div className="row-actions">
                <button type="button" className="secondary" onClick={() => setQuickOnly((q) => !q)}>{quickOnly ? "Show all" : `Show the ${card.issues}`}</button>
                <button type="button" className="secondary" onClick={() => { window.location.hash = `#/argus/desk?run=${encodeURIComponent(runId!)}`; }}>Ask about these results</button>
              </div>
            </section>
          )}
          <div className="rv-pills">
            {PILLS.map(([id, name]) => (
              <button key={id} type="button" aria-pressed={pill === id} onClick={() => setPill(id)}>{name} · {count(id)}</button>
            ))}
          </div>
          {list.isError && <p className="rv-error" role="alert">Open items could not be loaded.</p>}
          <div ref={table} className="rv-table" role="group" aria-label="Open items" onKeyDown={onQueueKey}>
            <div className="rv-row rv-row-head" aria-hidden="true">
              <span>Company</span><span>Field</span><span>Period</span><span>Value</span><span>Conf</span><span>Verifier</span><span>Review reason</span>
            </div>
            <div className="rv-rows">
              {list.isPending && <p className="rv-empty" role="status">Loading…</p>}
              {list.isSuccess && rows.length === 0 && <p className="rv-empty">Nothing is waiting here.</p>}
              {rows.map((r, i) => (
                <div key={r.key} className="rv-row" role="button" tabIndex={0} aria-current={i === at}
                  onClick={() => choose(i)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), choose(i))}>
                  <span>{r.company}{!runId && <small>{r.item.run_id.slice(0, 8)}</small>}</span>
                  <span className="rv-dim">{r.field}</span>
                  <span className="rv-dim">{r.period}</span>
                  <span className="rv-num">{r.value}</span>
                  <span className="rv-num rv-dim">{r.confidence}</span>
                  <span className={`rv-verifier rv-${r.verifier}`}>{r.verifier}</span>
                  <span>{r.reason}</span>
                </div>
              ))}
            </div>
          </div>
          <FieldCard ctx={ctx} />
        </div>
        {chosen && (
          <ItemPanel key={chosen.key} row={chosen} ctx={ctx} loadFailed={context.isError} openOnly={openOnly} overriding={overriding && canDecide} ready={!!ctx && !busy} error={error} note={note} onNote={setNote}
            onDecide={(d) => void decide(d)} onOpenOverride={() => setOverriding(true)} onCloseOverride={() => setOverriding(false)}
            onOverride={(value) => void decide("correct", { corrected_value: { value } })} />
        )}
      </div>
    </section>
  );
}
