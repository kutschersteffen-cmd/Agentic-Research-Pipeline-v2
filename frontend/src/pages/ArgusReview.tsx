import { RunName } from "../components/argus/RunName";
import { useCallback, useContext, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { BarrierBulkAccept, BulkAcceptResult, type BulkResult } from "../components/BarrierReview";
import { ItemHead, itemTabs } from "../components/review/ItemPanel";
import { ItemControls, REVIEW_KIND_LABEL, ReviewItemFields, fromReviewItem } from "../components/RunReviewList";
import { ReviewDone } from "../features/argus/projects/ReviewDone";
import { SignedInAs } from "../components/SignedInAs";
import { isProjectRun } from "../lib/argusProjects";
import { ARGUS_RUN_TYPES, label as runLabel } from "../lib/argusStart";
import { useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { isNumeric } from "../lib/fieldValue";
import { useOpenPanel } from "../lib/useOpenPanel";
import { useRuns } from "../lib/hubData";
import { plainKey } from "../lib/keys";
import { queryKeys } from "../lib/queryClient";
import { useMe } from "../lib/reviewer";
import { useItemDecision } from "../lib/useItemDecision";
import { ITEM_KIND_LABEL, type Me } from "../lib/reviewKeys";
import { decidedText, itemsFor, reviewRow, valueHead, waitsForSecond, type DecidedAs, type ReviewPill, type ReviewRow } from "../lib/reviewRows";
import { neighbour } from "../lib/rowFocus";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { AskPanelContext } from "../lib/useAskChat";
import { useListSearch } from "../lib/useListSearch";
import { alsoWaiting } from "../lib/workspaceCard";
import type { FlowAssist, Project, ReviewItem, ReviewableRunKind, WaitingCounts } from "../types";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

const itemKeyOf = (i: ReviewItem) => `${i.run_id}/${i.item_key}`;
/** The unit a correction is typed in; a yes/no answer or a text has none, whatever the extractor left there. */
const storedUnit = (i: ReviewItem): string | null => {
  const { unit, value } = (i.payload.field ?? {}) as { unit?: string | null; value?: unknown };
  return typeof value === "boolean" || (typeof value === "string" && !isNumeric(value)) ? null : unit ?? null;
};
const runKeyOf = (i: ReviewItem) => `${i.run_type}/${i.run_id}`;
const argusItems = (items: ReviewItem[]) => items.filter((i) => ARGUS_RUN_TYPES.includes(i.run_type));
/** A value of an Argus run is decided with Approve, Override and Reject; every other item with its own controls. */
const isArgusValue = (i: ReviewItem) => i.kind === "value" && ARGUS_RUN_TYPES.includes(i.run_type);
/** A number with its unit stays on one line. */
const isShort = (value: string) => value.length <= 16;
const PILLS: [ReviewPill, string][] = [["all", "All"], ["needs", "Needs you"], ["disagrees", "Verifier disagrees"], ["failed", "Failed"]];

function rowOf(i: ReviewItem, me: Me | null): ReviewRow {
  const row = { ...reviewRow(i), ...(waitsForSecond(i, me) && { reason: "Waiting for a second reviewer" }) };
  if (isArgusValue(i)) return row;
  const name = typeof i.payload.name === "string" ? i.payload.name : i.item_key.split(":").map((p) => p.replace(/_/g, " ")).join(" · ");
  return { ...row, company: name, field: `${REVIEW_KIND_LABEL[i.run_type]} · ${ITEM_KIND_LABEL[i.kind]}` };
}

/** Lowest confidence first, items without one last (a stable sort keeps the server's order among equals). */
function confidenceOf(i: ReviewItem): number {
  const c = i.payload.confidence ?? (i.payload.field as { confidence?: unknown } | undefined)?.confidence;
  return typeof c === "number" ? c : Infinity;
}

/** Ask ARP's sentence about a run's open values: shown at the top of the panel's Ask tab. */
function RunAskCard({ card, quickOnly, onToggle, onAsk }: { card: FlowAssist; quickOnly: boolean; onToggle: () => void; onAsk: () => void }) {
  return (
    <section className="card rv-ask" aria-label="Ask ARP">
      <p>{card.message}</p>
      <div className="row-actions">
        <button type="button" className="secondary" onClick={onToggle}>{quickOnly ? "Show all" : `Show the ${card.issues}`}</button>
        <button type="button" className="secondary" onClick={onAsk}><Icon name="Send" />Ask about these results</button>
      </div>
    </section>
  );
}

interface NeedsYou {
  /** `#/review/<kind>/<run id>`: the Show filter starts on that run. */
  pendingReview?: { kind: ReviewableRunKind; runId: string } | null;
  /** App's /api/waiting answer; null until it answers or when it fails, so the note never shows a guess. */
  waiting?: WaitingCounts | null;
}

/** #/argus/review[/<run id>[/<item key>]] and #/review[/<kind>/<run id>]: the open items in one table, the chosen one in the context
 * panel. The Argus screen shows the values of Argus runs (newest run first); with `needsYou` the same screen shows the open items of
 * every workspace, lowest confidence first. With a `project` (`#/argus/projects/<id>/review`): only the values of runs started from it. */
export function ArgusReview({ runId, itemKey, needsYou, project }: { runId: string | null; itemKey: string | null; needsYou?: NeedsYou; project?: Project }) {
  const all = !!needsYou;
  const queryClient = useQueryClient();
  const askPanel = useContext(AskPanelContext);
  const me = useMe();
  const reviewer = me?.name ?? "";
  const { runs } = useRuns();
  const [pill, setPill] = useState<ReviewPill>("needs");
  const [show, setShow] = useState(needsYou?.pendingReview ? `${needsYou.pendingReview.kind}/${needsYou.pendingReview.runId}` : "");
  const [picked, setPicked] = useState<string | null>(itemKey ? `${runId}/${itemKey}` : null);
  const [done, setDone] = useState<Map<string, DecidedAs | null>>(new Map());
  const [last, setLast] = useState<string | null>(null); // what was decided last, said above the table
  const [overriding, setOverriding] = useState(false);
  const [bulk, setBulk] = useState<BulkResult | null>(null);
  const [quickOnly, setQuickOnly] = useState(false);
  const table = useRef<HTMLDivElement>(null);
  const focusChosen = useRef(false);
  const focusedOnLoad = useRef(false);

  // Without a run id: the review items every screen shares (one request), filtered here. With one: that run's own list.
  const projectRuns = useMemo(() => (project ? new Set((runs ?? []).filter((r) => isProjectRun(r, project.project_id)).map((r) => r.run_id)) : null), [runs, project]);
  // A stable function: TanStack runs `select` again over every item whenever its identity changes.
  const pick = useCallback((items: ReviewItem[]) => (all ? items : argusItems(items).filter((i) => !projectRuns || projectRuns.has(i.run_id))), [all, projectRuns]);
  const shared = useQuery({ ...reviewItemsQuery, enabled: !runId && (!project || runs !== null), select: pick });
  const own = useQuery({ queryKey: [...queryKeys.reviewItems, "argus", runId], queryFn: () => api.listReviewItems(runId!).then((r) => r.items), enabled: !!runId });
  const list = runId ? own : shared;
  const created = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, r.created_at])), [runs]);
  const runNames = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, runLabel(r)])), [runs]);
  const allSorted = useMemo(() => {
    const raw = [...(list.data ?? [])];
    const sorted = all ? raw.sort((a, b) => confidenceOf(a) - confidenceOf(b)) : raw.sort((a, b) => (created.get(b.run_id) ?? "").localeCompare(created.get(a.run_id) ?? ""));
    return [...sorted.filter((i) => !waitsForSecond(i, me)), ...sorted.filter((i) => waitsForSecond(i, me))];
  }, [list.data, created, all, me]);
  const open = useMemo(() => allSorted.filter((i) => !done.has(itemKeyOf(i))), [allSorted, done]);
  const shownAll = useMemo(() => (show ? allSorted.filter((i) => runKeyOf(i) === show) : allSorted), [allSorted, show]);
  const shown = useMemo(() => (show ? open.filter((i) => runKeyOf(i) === show) : open), [open, show]);
  // Ask ARP's sentence about the run's open values, asked again after each decision (spec argus-assist-review item 14).
  const assist = useQuery({
    queryKey: ["argus", "run-assist", runId, done.size],
    queryFn: () => api.runAssist(runId!),
    enabled: !!runId,
    placeholderData: keepPreviousData,
  });
  const card = assist.isError || (assist.data?.issues ?? 0) <= 0 ? null : assist.data!;
  const quickKeys = useMemo(() => (quickOnly && card ? new Set(card.quick_keys) : null), [quickOnly, card]);
  const listed: ReviewRow[] = useMemo(
    () => itemsFor(pill === "all" ? shownAll : shown, pill).filter((i) => !quickKeys || quickKeys.has(i.item_key)).map((i) => {
      const r = rowOf(i, me);
      return done.has(r.key) ? { ...r, reason: ((d) => (d ? decidedText(d) : "Decided"))(done.get(r.key)) } : r;
    }),
    [shownAll, shown, pill, quickKeys, done, me],
  );
  // The field stays while the reviewer works a long list down to a few rows.
  const { shown: rows, search } = useListSearch(listed, (r) => `${r.company} ${r.field}`, "Search companies and fields", allSorted.length > 10);
  const at = Math.max(0, rows.findIndex((r) => r.key === picked));
  const chosen = rows[at] ?? null;
  const chosenKey = chosen?.key;
  useEffect(() => setOverriding(false), [chosenKey]); // a correction belongs to one value: the search can choose another while it is open
  const showPanel = useOpenPanel(!!chosen, undefined, true); // the decision box is in the panel: from 1101 px it opens with the first row, below it on the first pick
  const argusValue = !!chosen && isArgusValue(chosen.item);

  const context = useQuery({
    queryKey: ["review", "context", chosen?.item.run_id, chosen?.key],
    queryFn: () => api.getItemContext(chosen!.item.run_id, chosen!.item.item_key),
    enabled: !!chosen,
  });
  const ctx = context.data;
  const { busy, error, setError, note, decide } = useItemDecision(chosen?.item ?? null, ctx, finish);
  const canDecide = !!chosen && !!ctx && !busy && argusValue && !waitsForSecond(chosen.item, me);

  function choose(to: number) {
    const next = rows[Math.min(Math.max(to, 0), rows.length - 1)];
    if (!next) return;
    setPicked(next.key);
    setOverriding(false);
    setError(null);
    showPanel();
  }

  /** The chosen item is decided: it leaves the table and the next row is chosen. */
  function finish(as?: DecidedAs) {
    if (!chosen) return;
    const next = neighbour(rows, at);
    setDone((d) => new Map(d).set(chosen.key, as ?? null));
    setLast(`${as ? decidedText(as) : "Decided"}: ${chosen.company}, ${chosen.field}`);
    setPicked(next?.key ?? null);
    setOverriding(false);
    focusChosen.current = !!next;
  }

  // The panel's controls call these through one stable object, so the selection published to the panel does not change on every render.
  const latest = useRef({ decide, finish, about: askPanel.about });
  latest.current = { decide, finish, about: askPanel.about };
  const act = useMemo(() => ({
    approve: () => void latest.current.decide("approve"),
    reject: () => void latest.current.decide("reject"),
    override: (value: string) => void latest.current.decide("correct", { corrected_value: { value } }),
    finish: () => latest.current.finish(),
    openOverride: () => setOverriding(true),
    closeOverride: () => setOverriding(false),
    note: (text: string) => { note.current = text; },
    toggleQuick: () => setQuickOnly((q) => !q),
  }), []); // eslint-disable-line react-hooks/exhaustive-deps -- `note` is a ref

  // The chosen row takes focus after a key move or a decision, and once on load when nothing else has focus.
  useEffect(() => {
    if (!chosenKey) return;
    const onLoad = !focusedOnLoad.current && (!document.activeElement || document.activeElement === document.body);
    focusedOnLoad.current = true;
    if (focusChosen.current || onLoad) table.current?.querySelector<HTMLElement>('.rv-row[aria-current="true"]')?.focus(onLoad ? { focusVisible: false } : undefined); // no frame that nobody asked for
    focusChosen.current = false;
  }, [chosenKey]);

  /** A / C / R press the panel head's choice button of an item decided there, as they did on Needs you's card; submitting stays a click or Enter. */
  function openChoice(decision: string) {
    const button = document.querySelector<HTMLButtonElement>(`.ctx-head button[data-decision="${decision}"]:not(:disabled)`);
    if (!button) return;
    button.click();
    requestAnimationFrame(() => document.querySelector<HTMLElement>(".ctx-head .inline-fields :is(input, select, button):not(:disabled)")?.focus());
  }

  // In the table only: ↓ ↑ or J K choose; A approves, R rejects, E opens Override on a value of an Argus run; on any other item A, C, R open its choice.
  function onQueueKey(e: KeyboardEvent<HTMLDivElement>) {
    if (!plainKey(e.nativeEvent)) return;
    const k = e.key.toLowerCase();
    if (["arrowdown", "arrowup", "j", "k"].includes(k)) {
      e.preventDefault();
      const to = at + (k === "arrowdown" || k === "j" ? 1 : -1);
      focusChosen.current = rows[Math.min(Math.max(to, 0), rows.length - 1)]?.key !== chosenKey;
      choose(to);
    } else if (chosen && !argusValue) {
      if (k === "a" || k === "c" || k === "r") openChoice({ a: "approve", c: "correct", r: "reject" }[k]!);
    } else if (!canDecide) return;
    else if (k === "a") void decide("approve");
    else if (k === "r") void decide("reject");
    else if (k === "e") setOverriding(true);
  }

  // "Needs you" does not count what I approved first: it waits for someone else, it no longer needs me (F4-14).
  const count = (p: ReviewPill) => itemsFor(p === "all" ? shownAll : shown, p).filter((i) => p !== "needs" || !waitsForSecond(i, me)).length;
  // Needs you's run filter: each run with open items, plus a run opened from elsewhere.
  const runOptions = [...new Set([...open.map(runKeyOf), ...(needsYou?.pendingReview ? [`${needsYou.pendingReview.kind}/${needsYou.pendingReview.runId}`] : [])])];
  const barrierRuns = [...new Set(shown.filter((i) => i.run_type === "transition_barrier_derivation").map((i) => i.run_id))];

  const selection = useMemo<PanelSelection | null>(() => {
    const ask = card ? <RunAskCard card={card} quickOnly={quickOnly} onToggle={act.toggleQuick} onAsk={() => latest.current.about({ workspace: "argus", run_id: runId! }, `About these ${card.issues} open values of ${runId}: `)} /> : undefined;
    if (!chosen) return ask ? { title: "Review", detail: runId ?? undefined, ask, tabs: {} } : null;
    const { item } = chosen;
    const q = fromReviewItem(item);
    return {
      ...(argusValue ? valueHead(chosen) : { title: chosen.company, detail: chosen.field }),
      ask,
      tabs: itemTabs(item, ctx, context.isError, argusValue),
      actionsAtFoot: argusValue, // the decision stays in view below the excerpt, under a line
      actions: argusValue ? (
        <ItemHead key={chosen.key} overriding={overriding && (canDecide || busy)} unit={storedUnit(item)} ready={canDecide} busy={busy} error={error} loadFailed={context.isError}
          onNote={act.note} onDecide={(d) => (d === "approve" ? act.approve() : act.reject())} onOpenOverride={act.openOverride} onOverride={act.override} onCloseOverride={act.closeOverride} />
      ) : (
        <div className="rv-head-controls" key={chosen.key}>
          <ReviewItemFields item={q.item} reviewKind={item.kind} />
          <ItemControls q={q} reviewer={reviewer} onDone={act.finish} />
        </div>
      ),
    };
  }, [chosen, argusValue, ctx, context.isError, overriding, canDecide, busy, error, card, quickOnly, runId, reviewer, act]);
  useContextSelection(selection);

  if (project && list.isSuccess && open.length === 0) return <ReviewDone project={project} />;
  return (
    <section className="rv" aria-label="Review">
      {!project && <header className="page-bar"><h1>{all ? "Needs you" : runId ? "Review" : "Open reviews"}</h1></header>}
      <div className="rv-body">
        <div className="rv-main" aria-busy={list.isPending}>
          {(all || runId) && <div className="page-sub">
            <p className="page-what rv-what">
              <span className={count("needs") > 0 ? "rv-need" : undefined}>{!list.data ? <>&nbsp;</> : `${count("needs").toLocaleString("en-US")} need you`}</span>
              {runId && <RunName runId={runId} />}
            </p>
            {runId && <div className="scr-actions"><a className="button-link" href={`#/argus/run/${encodeURIComponent(runId)}`}>Continue to results</a></div>}
          </div>}
          {all && (
            <>
              <p className="help-text">Low-confidence verdicts, ungrounded citations and uncertain calls wait here, lowest confidence first. Nothing flagged reaches an export until a named person approves it.</p>
              <div className="toolbar">
                <label className="field-label inline-label">
                  Show
                  <select value={show} onChange={(e) => setShow(e.target.value)}>
                    <option value="">All runs ({open.length} items)</option>
                    {runOptions.map((r) => (
                      <option key={r} value={r}>
                        {REVIEW_KIND_LABEL[r.slice(0, r.indexOf("/")) as ReviewableRunKind]}: {r.slice(r.indexOf("/") + 1)} ({open.filter((i) => runKeyOf(i) === r).length})
                      </option>
                    ))}
                  </select>
                </label>
                <button type="button" className="secondary" onClick={() => void list.refetch()} disabled={list.isFetching} aria-busy={list.isFetching}><Icon name="Refresh" />Refresh</button>
                {!reviewer.trim() && <SignedInAs compact />}
              </div>
              {barrierRuns.map((id) => (
                <BarrierBulkAccept key={id} runId={id} itemKeys={shown.filter((i) => i.run_id === id).map((i) => i.item_key)}
                  onResult={(r) => { setBulk(r); void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems }); }} />
              ))}
              {bulk && <BulkAcceptResult result={bulk} />}
              {needsYou.waiting && alsoWaiting(needsYou.waiting).map((a) => <p key={a.href} className="help-text"><a href={a.href}>{a.text}</a></p>)}
            </>
          )}
          <div className="rv-tools">
            <div className="chips">
              {PILLS.map(([id, name]) => (
                <button key={id} type="button" aria-pressed={pill === id} onClick={() => setPill(id)}>{name}{list.data && ` · ${count(id).toLocaleString("en-US")}`}</button>
              ))}
            </div>
            {search}
            {last && <p className="rv-last"><Icon name="Done" />{last}</p>}
          </div>
          {list.isError && <LoadError what="Open items" error={list.error} className="rv-error" />}
          <div ref={table} className="rv-table" role="group" aria-label="Open items" onKeyDown={onQueueKey}>
            <table className="plain-table rv-grid phone-rows">
              <thead>
                <tr>
                  <th scope="col">Company</th><th scope="col">Field</th><th scope="col">Period</th><th scope="col">Value</th><th scope="col">Conf</th><th scope="col">Verifier</th><th scope="col">Review reason</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={r.key} className="rv-row" tabIndex={0} aria-current={i === at} onClick={() => choose(i)}
                    onKeyDown={(e) => e.target === e.currentTarget && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), choose(i))}>
                    <td data-under={[r.field, r.period].filter((x) => x !== "—").join(" · ")}><span className="rv-company" title={r.company}>{r.company}</span>{!runId && !all && <small> {runNames.get(r.item.run_id) ?? r.item.run_id}</small>}</td>
                    <td className="rv-dim">{r.field}</td>
                    <td className="rv-dim">{r.period}</td>
                    <td className={isShort(r.value) ? "rv-num rv-short" : "rv-num"}>{r.value}</td>
                    <td className="rv-num rv-dim">{r.confidence}</td>
                    <td className={`rv-verifier rv-${r.verifier}`}>{r.verifier}</td>
                    <td>{r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {list.isPending && <p className="rv-empty loading" role="status">Loading…</p>}
            {list.isSuccess && listed.length === 0 && <p className="rv-empty">Nothing is waiting here.</p>}
          </div>
        </div>
      </div>
    </section>
  );
}
