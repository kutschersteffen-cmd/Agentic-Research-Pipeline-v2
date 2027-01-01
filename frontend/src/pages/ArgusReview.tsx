import { Count } from "../components/Count";
import { RunGone } from "../components/argus/RunGone";
import { RunName } from "../components/argus/RunName";
import { Fragment, useCallback, useContext, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { apiMessage, isRunGone } from "../lib/apiError";
import { say } from "../lib/announce";
import { reopenPart } from "../lib/inbox";
import { BarrierBulkAccept, BulkAcceptResult, type BulkResult } from "../components/BarrierReview";
import { ItemHead, itemTabs } from "../components/review/ItemPanel";
import { ItemControls, REVIEW_KIND_LABEL, ReviewItemFields, fromReviewItem } from "../components/RunReviewList";
import { ReviewDone } from "../features/argus/projects/ReviewDone";
import { SignedInAs } from "../components/SignedInAs";
import { Select } from "../components/ui/Select";
import { isProjectRun } from "../lib/argusProjects";
import { ARGUS_RUN_TYPES, label as runLabel } from "../lib/argusStart";
import { useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { isNumeric } from "../lib/fieldValue";
import { useOpenPanel } from "../lib/useOpenPanel";
import { useRuns } from "../lib/hubData";
import { modalOpen, plainKey } from "../lib/keys";
import { queryKeys } from "../lib/queryClient";
import { useMe } from "../lib/reviewer";
import { approveValue, useItemDecision } from "../lib/useItemDecision";
import { ITEM_KIND_LABEL, type Me } from "../lib/reviewKeys";
import { CRITICAL_REVIEW, WAITING, approvedLine, decidedLine, decidedText, groupOf, grouped, reasonChip, reviewRow, valueHead, waitsForSecond, type DecidedAs, type ReviewRow } from "../lib/reviewRows";
import { neighbour } from "../lib/rowFocus";
import { reviewItemsQuery } from "../lib/sharedQueries";
import { AskPanelContext } from "../lib/useAskChat";
import { useAddressListSearch } from "../lib/useListSearch";
import { useNarrow } from "../lib/useNarrow";
import { alsoWaiting } from "../lib/workspaceCard";
import type { FlowAssist, Project, ReviewItem, ReviewableRunKind, WaitingCounts } from "../types";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { NO_ANSWER } from "../lib/saveError";
import { isUnanswered } from "../lib/storing";
import { GAP } from "../lib/gap";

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
const ALL_RUNS = "all runs"; // the Show list needs a value for "every run"

/** What was decided last, with Undo: above the table, and in the panel below 1101 px, where the panel covers the page. The announcer speaks the decision itself. */
const lastLine = (last: Last | null, undoing: boolean, onUndo: () => void) => last && (
  <>
    <p className="rv-last" data-failed={last.failed || undefined}><Icon name={last.failed ? "Alert" : "Done"} />{last.text}</p>
    {last.undo && <button type="button" className="link-button" disabled={undoing} aria-busy={undoing} onClick={onUndo}><Icon name="Undo" />Undo</button>}
  </>
);

/** What can be taken back of the last action: the value's row, its run and key, and the time of its decision. */
interface Takeback { key: string; runId: string; itemKey: string; at: string }
/** The line above the table: what was decided last; `undo` is what the button takes back, `failed` marks a text that says something went wrong. */
interface Last { text: string; undo: Takeback[] | null; failed?: boolean }

function rowOf(i: ReviewItem, me: Me | null): ReviewRow {
  const row = { ...reviewRow(i), ...(waitsForSecond(i, me) && { reason: WAITING }) };
  if (isArgusValue(i)) return row;
  const name = typeof i.payload.name === "string" ? i.payload.name : i.item_key.split(":").map((p) => p.replace(/_/g, " ")).join(GAP);
  return { ...row, company: name, field: `${REVIEW_KIND_LABEL[i.run_type]}${GAP}${ITEM_KIND_LABEL[i.kind]}` };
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
  const [chip, setChip] = useState("needs"); // `all`, `needs`, or the name of a reason chip
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [progress, setProgress] = useState<[number, number] | null>(null); // which of how many ticked values `Approve n selected` is on
  const approving = progress !== null;
  const [refused, setRefused] = useState<string[]>([]); // one line for the values ARP refused, one for the value that got no answer
  const [show, setShow] = useState(needsYou?.pendingReview ? `${needsYou.pendingReview.kind}/${needsYou.pendingReview.runId}` : "");
  const [picked, setPicked] = useState<string | null>(itemKey ? `${runId}/${itemKey}` : null);
  const [done, setDone] = useState<Map<string, DecidedAs | null>>(new Map());
  const [last, setLast] = useState<Last | null>(null); // what was decided last, said above the table
  const [undoing, setUndoing] = useState(false);
  const covered = useNarrow("(max-width: 759px)"); // on a phone the panel covers the page, and with it the line above the table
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
  // Every row of the list with the one chip it stands under; a row decided here says what was decided.
  const labelled = useMemo(() => shownAll.map((i) => {
    const r = rowOf(i, me);
    const decided = done.has(r.key);
    return { row: decided ? { ...r, reason: ((d) => (d ? decidedText(d) : "Decided"))(done.get(r.key)) } : r, chip: reasonChip(r, decided) };
  }), [shownAll, done, me]);
  // "Needs you" does not count what I approved first: it waits for someone else, it no longer needs me (F4-14).
  const need = labelled.filter((l) => !done.has(l.row.key) && !waitsForSecond(l.row.item, me)).length;
  const chips = useMemo(() => {
    const n = new Map<string, number>();
    labelled.forEach((l) => n.set(l.chip, (n.get(l.chip) ?? 0) + 1));
    return [...n].sort((a, b) => Number(b[0] === CRITICAL_REVIEW) - Number(a[0] === CRITICAL_REVIEW) || b[1] - a[1] || a[0].localeCompare(b[0]));
  }, [labelled]);
  const active = chip === "all" || chip === "needs" || chips.some(([name]) => name === chip) ? chip : "needs"; // the chip of a reason with no row left gives way
  const listed: ReviewRow[] = useMemo(
    () => grouped(labelled.filter((l) => (active === "all" || (active === "needs" ? !done.has(l.row.key) : l.chip === active)) && (!quickKeys || quickKeys.has(l.row.item.item_key))).map((l) => l.row)),
    [labelled, active, quickKeys, done],
  );
  // The field stays while the reviewer works a long list down to a few rows.
  const { shown: rows, search } = useAddressListSearch(listed, (r) => `${r.company} ${r.field}`, "Search companies and fields", allSorted.length > 10);
  // A value from a link that is not in the list (ARP accepted it by itself, or a person decided it) is loaded by its key; no other value opens in its place.
  const outside = !!picked && list.isSuccess && !allSorted.some((i) => itemKeyOf(i) === picked);
  const byKey = useQuery({ queryKey: ["review", "context", runId, picked], queryFn: () => api.getItemContext(runId!, itemKey!), enabled: outside && !!runId && !!itemKey && picked === `${runId}/${itemKey}` });
  const byKeyRow = useMemo(() => (byKey.data ? rowOf(byKey.data.item, me) : null), [byKey.data, me]);
  const at = outside ? -1 : Math.max(0, rows.findIndex((r) => r.key === picked));
  const chosen = outside ? byKeyRow : rows[at] ?? null;
  const chosenKey = chosen?.key;
  useEffect(() => setLast(null), [runId, project?.project_id, all]); // leaving the page ends the line; the Inbox, Done, takes a decision back after that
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
  const canDecide = !!chosen && !!ctx && !busy && !approving && !undoing && argusValue && !waitsForSecond(chosen.item, me);

  // Several at once: a checkbox on each value `Approve` is offered on; the ticked ones are approved one after the other, in the order of the list.
  const canTick = (r: ReviewRow) => isArgusValue(r.item) && !done.has(r.key) && !waitsForSecond(r.item, me);
  const picks = rows.filter((r) => ticked.has(r.key) && canTick(r));
  function tick(key: string, on: boolean) {
    setTicked((t) => { const next = new Set(t); if (on) next.add(key); else next.delete(key); return next; });
    setRefused([]);
  }
  async function approveSelected() {
    setRefused([]);
    const reasons: string[] = [];
    let unanswered: string | null = null;
    const approved: DecidedAs[] = [];
    const taken: Takeback[] = [];
    const okRows: ReviewRow[] = [];
    for (const [at, r] of picks.entries()) {
      setProgress([at + 1, picks.length]);
      try {
        const as = await approveValue(r.item);
        approved.push(as);
        okRows.push(r);
        if (as.at) taken.push({ key: r.key, runId: r.item.run_id, itemKey: r.item.item_key, at: as.at });
        setDone((d) => new Map(d).set(r.key, as));
        tick(r.key, false);
      } catch (err) {
        // It stays in the list, ticked; without an answer the next ones are not sent and stay ticked too.
        if (isUnanswered(err)) { unanswered = err.message; break; }
        reasons.push(apiMessage(err));
      }
    }
    setProgress(null);
    setRefused([...(reasons.length ? [`${reasons.length} of ${picks.length} could not be approved: ${[...new Set(reasons)].join(" ")}`] : []), ...(unanswered ? [unanswered] : [])]);
    if (approved.length) {
      setLast({ text: approved.length === 1 ? decidedLine("approve", okRows[0].company, okRows[0].field, approved[0].state) : approvedLine(approved), undo: taken.length ? taken : null });
    }
    requestAnimationFrame(() => table.current?.querySelector<HTMLElement>('.rv-row[aria-current="true"]')?.focus()); // the button that had the focus is gone
  }

  function choose(to: number) {
    const next = rows[Math.min(Math.max(to, 0), rows.length - 1)];
    if (!next) return;
    setPicked(next.key);
    setOverriding(false);
    setError(null);
    showPanel();
  }

  /** Takes back everything of the last action, one value after the other; what the server refuses stays decided. The first value without an answer ends it:
   * that one and the values not sent yet keep their Undo. While it runs nothing else is decided. */
  async function undo() {
    const items = last?.undo;
    if (!items || undoing) return;
    setUndoing(true);
    const back: string[] = [];
    let stuck: Takeback[] = [];
    const reasons: string[] = [];
    for (const [at, u] of items.entries()) {
      try {
        await reopenPart(`values:${u.runId}`, u.itemKey, u.at);
        back.push(u.key);
      } catch (err) {
        if (isUnanswered(err)) { stuck = items.slice(at); reasons.push(NO_ANSWER); break; }
        reasons.push(apiMessage(err));
      }
    }
    if (back.length) {
      setDone((d) => { const next = new Map(d); back.forEach((k) => next.delete(k)); return next; });
      // The value is read again before anything can be decided on it: its etag changed with the decision that was taken back.
      const read = Promise.all([queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems }), queryClient.invalidateQueries({ queryKey: ["review", "context"] })]);
      if (!stuck.length) await read; // when ARP does not answer, nobody waits for these reads too
      setPicked(back[0]);
      setOverriding(false);
      setError(null);
      focusChosen.current = true;
      showPanel();
    }
    const failed = items.length - back.length;
    const result: Last = failed
      ? { text: `${failed} of ${items.length} could not be taken back: ${[...new Set(reasons.map((r) => r.replace(/\.$/, "")))].join(". ")}.`, undo: stuck.length ? stuck : null, failed: true }
      : { text: `${back.length} value${back.length === 1 ? " is" : "s are"} open again.`, undo: null };
    setLast(result);
    say(result.text); // a decision is spoken by the announcer already; this result is not
    setUndoing(false);
  }

  /** The chosen item is decided: it leaves the table and the next row is chosen. */
  function finish(as?: DecidedAs, other?: string) {
    if (!chosen) return;
    const next = neighbour(rows, at);
    setDone((d) => new Map(d).set(chosen.key, as ?? null));
    const undo = as?.at && isArgusValue(chosen.item) ? [{ key: chosen.key, runId: chosen.item.run_id, itemKey: chosen.item.item_key, at: as.at }] : null;
    setLast({ text: decidedLine(as?.decision ?? other, chosen.company, chosen.field, as?.state), undo });
    setPicked(next?.key ?? null);
    setOverriding(false);
    focusChosen.current = !!next;
  }

  // The panel's controls call these through one stable object, so the selection published to the panel does not change on every render.
  const latest = useRef({ decide, finish, undo, about: askPanel.about });
  latest.current = { decide, finish, undo, about: askPanel.about };
  const act = useMemo(() => ({
    approve: () => void latest.current.decide("approve"),
    reject: () => void latest.current.decide("reject"),
    override: (value: string) => void latest.current.decide("correct", { corrected_value: { value } }),
    finish: (recorded?: { decision: string }) => latest.current.finish(undefined, recorded?.decision),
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
    const onBox = e.target instanceof HTMLInputElement && e.target.type === "checkbox"; // a tick is no typing: the keys work from it too
    if (onBox ? e.ctrlKey || e.altKey || e.metaKey || modalOpen() : !plainKey(e.nativeEvent)) return;
    const k = e.key.toLowerCase();
    const moves = ["arrowdown", "arrowup", "j", "k"].includes(k);
    if (onBox && !moves && (e.target as HTMLElement).closest("tr")?.getAttribute("aria-current") !== "true") return; // A, R and E decide the open value, so from a tick only when its row is the open one
    if (moves) {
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
        <>
        {covered && last && <div className="rv-line rv-line-panel">{lastLine(last, undoing, () => void latest.current.undo())}</div>}
        <ItemHead key={chosen.key} overriding={overriding && (canDecide || busy)} unit={storedUnit(item)} finding={chosen.finding} ready={canDecide} busy={busy} error={error} loadFailed={context.isError}
          onNote={act.note} onDecide={(d) => (d === "approve" ? act.approve() : act.reject())} onOpenOverride={act.openOverride} onOverride={act.override} onCloseOverride={act.closeOverride} />
        </>
      ) : (
        <div className="rv-head-controls" key={chosen.key}>
          <ReviewItemFields item={q.item} reviewKind={item.kind} />
          <ItemControls q={q} reviewer={reviewer} onDone={act.finish} />
        </div>
      ),
    };
  }, [chosen, argusValue, ctx, context.isError, overriding, canDecide, busy, error, card, quickOnly, runId, reviewer, act, covered, last, undoing]);
  useContextSelection(selection);

  // The line keeps its room from the start, so the table does not move when it appears.
  const undoLine = <div className="rv-line">{lastLine(last, undoing, () => void undo())}</div>;
  if (project && list.isSuccess && open.length === 0) return <><div className="rv-line-done">{undoLine}</div><ReviewDone project={project} /></>;
  if (runId && isRunGone(list.error)) {
    return (
      <section className="rv" aria-label="Review">
        <header className="page-bar"><h1>Review</h1></header>
        <RunGone />
      </section>
    );
  }
  return (
    <section className="rv" aria-label="Review">
      {!project && <header className="page-bar"><h1>{all ? "Needs you" : runId ? "Review" : "Open reviews"}</h1></header>}
      <div className="rv-body">
        <div className="rv-main" aria-busy={list.isPending}>
          <div className="page-sub">
            <p className="page-what rv-what">
              <span className={need > 0 ? "rv-need" : undefined}>{!list.data ? <>&nbsp;</> : `${need.toLocaleString("en-US")} ${all ? "item" : "value"}${need === 1 ? " needs" : "s need"} a decision`}</span>
              {runId && <RunName runId={runId} />}
            </p>
            {(picks.length > 0 || approving || runId) && <div className="scr-actions">
              {(picks.length > 0 || approving) && <button type="button" onClick={() => void approveSelected()} disabled={approving || undoing} aria-busy={approving}><Icon name="Approve" />{progress ? `Approving ${progress[0]} of ${progress[1]}` : `Approve ${picks.length} selected`}</button>}
              {runId && <a className="button-link secondary" href={`#/argus/run/${encodeURIComponent(runId)}`}>Continue to results</a>}
            </div>}
          </div>
          {refused.map((line) => <p key={line} className="rv-error rv-refused" role="alert">{line}</p>)}
          {all && (
            <>
              <p className="help-text">Low-confidence verdicts, ungrounded citations and uncertain calls wait here, lowest confidence first. Nothing flagged reaches an export until a named person approves it.</p>
              <div className="toolbar">
                <label className="field-label inline-label">
                  Show
                  <Select value={show || ALL_RUNS} onChange={(v) => setShow(v === ALL_RUNS ? "" : v)} options={[
                    { value: ALL_RUNS, label: `All runs (${open.length} items)` },
                    ...runOptions.map((r) => ({ value: r, label: `${REVIEW_KIND_LABEL[r.slice(0, r.indexOf("/")) as ReviewableRunKind]}: ${r.slice(r.indexOf("/") + 1)} (${open.filter((i) => runKeyOf(i) === r).length})` })),
                  ]} />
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
            <div className="chips" role="group" aria-label="Reason">
              {[{ id: "all", name: "All", n: labelled.length }, { id: "needs", name: "Needs you", n: need }, ...chips.map(([name, n]) => ({ id: name, name, n }))].map(({ id, name, n }) => (
                <button key={id} type="button" aria-pressed={active === id} onClick={() => setChip(id)}>{name}<Count n={list.data && n} /></button>
              ))}
            </div>
            {search}
            {undoLine}
          </div>
          {list.isError && <LoadError what="Open items" error={list.error} className="rv-error" />}
          <div ref={table} className="rv-table" role="group" aria-label="Open items" onKeyDown={onQueueKey}>
            <table className="plain-table rv-grid phone-rows">
              <thead>
                <tr><th scope="col">Value of</th><th scope="col">Reads</th><th scope="col">Year</th></tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const group = groupOf(r);
                  return (
                    <Fragment key={r.key}>
                      {(i === 0 || groupOf(rows[i - 1]).key !== group.key) && (
                        <tr className="rv-group"><th scope="rowgroup" colSpan={3}>{group.title}{!runId && !all && <small> {runNames.get(r.item.run_id) ?? r.item.run_id}</small>}</th></tr>
                      )}
                      <tr className="rv-row" tabIndex={0} aria-current={i === at} onClick={() => choose(i)}
                        onKeyDown={(e) => e.target === e.currentTarget && (e.key === "Enter" || e.key === " ") && (e.preventDefault(), choose(i))}>
                        <td>
                          <span className="rv-first">
                            {canTick(r)
                              ? <input type="checkbox" aria-label={`Select ${group.title}, ${r.field} ${r.period === "—" ? "" : r.period}`.trim()} checked={ticked.has(r.key)} disabled={approving} onClick={(e) => e.stopPropagation()} onChange={(e) => tick(r.key, e.target.checked)} />
                              : <span className="rv-tick" aria-hidden="true" />}
                            <span className="rv-field-name"><span className="rv-company" title={r.field}>{r.field}</span>{(r.reason === WAITING || done.has(r.key)) ? <small>{r.reason}</small> : r.finding && <small className="rv-finding-line" title={r.finding}><b>{CRITICAL_REVIEW}:</b> {r.finding}</small>}</span>
                          </span>
                        </td>
                        <td data-label="Reads" className={isShort(r.value) ? "rv-num rv-short" : "rv-num"}>{r.value}</td>
                        <td data-label="Year" className="rv-dim">{r.period}</td>
                      </tr>
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
            {list.isPending && <p className="rv-empty loading" role="status">Loading…</p>}
            {list.isSuccess && listed.length === 0 && <p className="rv-empty">Nothing is waiting here.</p>}
            {outside && byKey.isError && <p className="rv-empty" role="alert">This value was not found.</p>}
          </div>
        </div>
      </div>
    </section>
  );
}
