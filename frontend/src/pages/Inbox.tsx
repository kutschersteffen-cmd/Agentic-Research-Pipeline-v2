import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { itemTabs } from "../components/review/ItemPanel";
import { ItemControls, ReviewItemFields, fromReviewItem } from "../components/RunReviewList";
import { ReviewControls } from "../components/ReviewControls";
import { announce } from "../lib/announce";
import { age, inPanel, type InboxKind, type InboxRow } from "../lib/inbox";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { plainKey } from "../lib/keys";
import { decisionChoices } from "../lib/reviewKeys";
import { neighbour } from "../lib/rowFocus";
import { useMe } from "../lib/reviewer";
import { useInboxRows } from "../lib/useInbox";
import { useNarrow } from "../lib/useNarrow";
import type { ItemContext, ItemDecisionBody } from "../types";
import "../styles/inbox.css";

const CHIPS: ("All" | InboxKind)[] = ["All", "Classification", "Document", "Rating", "Action", "Fields", "Runs", "Stewardship"];

/** The chip `?kind=<Kind>` names; an unknown kind is All. */
const chipFromSearch = (search: string): "All" | InboxKind => {
  const kind = new URLSearchParams(search).get("kind");
  return CHIPS.find((c) => c === kind) ?? "All";
};

/** Writes the chip into the address as `?kind=` (All removes it) without a history entry, so a reload keeps the chip and Back skips the chips. */
function replaceChip(chip: "All" | InboxKind) {
  const [path, query = ""] = window.location.hash.split("?");
  const params = new URLSearchParams(query);
  if (chip === "All") params.delete("kind");
  else params.set("kind", chip);
  const next = params.toString();
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}${path}${next ? `?${next}` : ""}`);
}

/** The row `?item=<run>/<key>` or `?rating=<id>/<version>` names, as its key. */
function keyFromSearch(search: string): string | null {
  const q = new URLSearchParams(search);
  const rating = q.get("rating");
  const action = q.get("action");
  return q.get("item") ?? (rating ? `rating/${rating}` : action ? `action/${action}` : null);
}

function ActionSource({ row }: { row: InboxRow }) {
  const a = row.action!;
  return (
    <div className="inbox-results">
      <p><b>Proposed by:</b> {a.proposed_by}{a.skill_id ? ` · Skill: ${a.skill_id}` : ""}</p>
      <p><b>Target:</b> {a.target_entity_kind} <code>{a.target_entity_id}</code></p>
      <p><b>Rationale:</b> {a.rationale}</p>
      <pre className="mono">{JSON.stringify(a.payload, null, 2)}</pre>
    </div>
  );
}

function RatingSource({ id, version }: { id: string; version: number }) {
  const results = useQuery({ queryKey: ["ratings", "results", id, version], queryFn: () => api.ratingResults(id, version) });
  if (results.isError) return <p className="rv-error" role="alert">Could not load the results.</p>;
  if (!results.data) return <p className="rv-empty" role="status">Loading…</p>;
  const companies = results.data.companies;
  return (
    <div className="inbox-results">
      <p>{companies.length} {companies.length === 1 ? "company" : "companies"} rated. <a href={`#/argus/ratings/${encodeURIComponent(id)}`}>Open the rating</a></p>
      <table>
        <thead><tr><th>Company</th><th>Letter</th><th>Score</th></tr></thead>
        <tbody>
          {companies.slice(0, 15).map((c) => (
            <tr key={c.issuer_ref}><td>{c.company ?? c.issuer_ref}</td><td>{c.letter ?? "—"}</td><td>{c.score === null ? "—" : c.score.toFixed(1)}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The decisions of one row in the panel: Approve, Override and Reject for a review item (the ones its kind allows), Ratify for a rating. */
function DecisionBox({ row, onDone }: { row: InboxRow; onDone: () => void }) {
  const queryClient = useQueryClient();
  const me = useMe();
  const [overriding, setOverriding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const item = row.review;
  const choices = item ? decisionChoices(item.kind, item.run_type) : [];

  async function run(what: () => Promise<unknown>, said: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await what();
      announce(`${said}: ${row.item}`);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  /** The body today's Needs you sent: approve is `confirmed`, a reject `other`; the context's etag comes from the cache or a read. */
  const decide = (decision: "approve" | "reject") => run(async () => {
    const { run_id: runId, item_key: itemKey } = item!;
    const ctx = await queryClient.fetchQuery<ItemContext>({ queryKey: ["review", "context", runId, itemKey], queryFn: () => api.getItemContext(runId, itemKey), staleTime: 0 });
    const body: ItemDecisionBody = { decision, reason_code: decision === "approve" ? "confirmed" : "other", corrected_value: null, correction_citation: null, comment: null, context_etag: ctx.etag };
    return api.decideItem(runId, itemKey, body);
  }, decision === "approve" ? "Approved" : "Rejected");

  if (row.action) {
    const { action_id: actionId } = row.action;
    return (
      <div data-box="decision" className="inbox-decision">
        <div className="rv-actions">
          <button type="button" data-act="approve" disabled={busy} onClick={() => void run(() => api.approveOntologyAction(actionId), "Approved")}>Approve</button>
          <button type="button" className="rv-ghost rv-reject" data-act="reject" disabled={busy} onClick={() => void run(() => api.rejectOntologyAction(actionId), "Rejected")}>Reject</button>
        </div>
        {error && <p className="rv-error" role="alert">{error}</p>}
      </div>
    );
  }
  if (row.rating) {
    const { id, version } = row.rating;
    return (
      <div data-box="decision" className="inbox-decision">
        <div className="rv-actions">
          <button type="button" data-act="approve" disabled={busy} onClick={() => void run(() => api.ratifyRating(id, version), "Ratified")}>Ratify</button>
        </div>
        {error && <p className="rv-error" role="alert">{error}</p>}
      </div>
    );
  }
  if (choices.length === 0) {
    // The legacy kinds decide through their own run's endpoint: today's controls.
    const q = fromReviewItem(item!);
    return (
      <div data-box="decision" className="inbox-decision">
        <ReviewItemFields item={q.item} reviewKind={item!.kind} />
        <ItemControls q={q} reviewer={me?.name ?? ""} onDone={onDone} />
      </div>
    );
  }
  return (
    <div data-box="decision" className="inbox-decision">
      <div className="rv-actions">
        {choices.includes("approve") && <button type="button" data-act="approve" disabled={busy} onClick={() => void decide("approve")}>Approve</button>}
        {choices.includes("correct") && <button type="button" className="rv-ghost" data-act="override" aria-expanded={overriding} onClick={() => setOverriding(!overriding)}>Override</button>}
        {choices.includes("reject") && <button type="button" className="rv-ghost rv-reject" data-act="reject" disabled={busy} onClick={() => void decide("reject")}>Reject</button>}
      </div>
      {overriding && (
        <ReviewControls runId={item!.run_id} itemKey={item!.item_key} item={item!} compact start="correct" choices={["correct"]} labels={{ correct: "Override" }}
          onDone={() => { setOverriding(false); announce(`Corrected: ${row.item}`); onDone(); }} />
      )}
      {error && <p className="rv-error" role="alert">{error}</p>}
    </div>
  );
}

/** `#/inbox`: everything that waits for a person, one table. A classification, document or rating row is chosen into the panel and
 * decided there (Action rows are pending ontology action proposals); a Fields, Runs or Stewardship row opens the page that decides it. */
export function Inbox({ search }: { search: string }) {
  const { rows: all, loaded, failed } = useInboxRows();
  const phone = useNarrow("(max-width: 759px)");
  const [chip, setChip] = useState<"All" | InboxKind>(() => chipFromSearch(search));
  const [picked, setPicked] = useState<string | null>(() => keyFromSearch(search));
  const [done, setDone] = useState<Set<string>>(new Set());
  const table = useRef<HTMLTableElement>(null);
  const open = useMemo(() => all.filter((r) => !done.has(r.key)), [all, done]);
  const rows = useMemo(() => (chip === "All" ? open : open.filter((r) => r.kind === chip)), [open, chip]);
  // The rows the panel decides; J and K and the first choice stay among them.
  const deciding = useMemo(() => rows.filter(inPanel), [rows]);
  // The first one is chosen on open from 760 px; a phone starts on the list.
  const chosen = deciding.find((r) => r.key === picked) ?? (phone ? null : deciding[0] ?? null);
  const at = chosen ? deciding.indexOf(chosen) : -1;
  const now = new Date();

  const item = chosen?.review ?? null;
  const context = useQuery({
    queryKey: ["review", "context", item?.run_id, item?.item_key],
    queryFn: () => api.getItemContext(item!.run_id, item!.item_key),
    enabled: !!item,
    staleTime: Infinity,
  });

  function finish() {
    if (!chosen) return;
    const next = neighbour(deciding, at);
    setDone((d) => new Set(d).add(chosen.key));
    setPicked(next?.key ?? null);
    // The decided row and the button that was pressed are gone: keyboard focus goes to the next row, not to the top of the page (F2-10).
    requestAnimationFrame(() => {
      if (document.activeElement && document.activeElement !== document.body) return;
      const target = next ? table.current?.querySelector<HTMLElement>(`[data-row="${CSS.escape(next.key)}"] .inbox-pick`) : document.querySelector<HTMLElement>(".inbox-chips button");
      target?.focus();
    });
  }
  const latest = useRef(finish);
  latest.current = finish;

  const selection = useMemo<PanelSelection | null>(() => {
    if (!chosen) return null;
    const tabs: PanelSelection["tabs"] = chosen.action
      ? { source: <ActionSource key={chosen.key} row={chosen} /> }
      : chosen.rating
        ? { source: <RatingSource key={chosen.key} id={chosen.rating.id} version={chosen.rating.version} /> }
        : itemTabs(chosen.review!, context.data, context.isError, false);
    return {
      title: chosen.item,
      detail: `${chosen.kind} · ${chosen.subject} · ${age(chosen.since, new Date())}`,
      actions: <DecisionBox key={chosen.key} row={chosen} onDone={() => latest.current()} />,
      tabs,
    };
  }, [chosen, context.data, context.isError]);
  useContextSelection(selection);
  // Below 1101 px the panel starts closed: choosing a row opens it, so its decision box and the A, O and R keys work.
  const showPanel = useContext(PanelShowContext);
  const showRef = useRef(showPanel);
  showRef.current = showPanel;
  const pick = (row: InboxRow) => {
    if (!inPanel(row)) {
      window.location.hash = row.href.slice(1);
      return;
    }
    setPicked(row.key);
    showRef.current();
  };

  // J K move the selection; A, O and R press the panel's Approve (or Ratify), Override and Reject when the row has them.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!plainKey(e)) return;
      const k = e.key.toLowerCase();
      if (k === "j" || k === "k") {
        const next = deciding[Math.min(Math.max(at + (k === "j" ? 1 : -1), 0), deciding.length - 1)];
        if (next) {
          pick(next);
          table.current?.querySelector<HTMLElement>(`[data-row="${CSS.escape(next.key)}"]`)?.scrollIntoView?.({ block: "nearest" });
        }
      } else if (k === "a" || k === "o" || k === "r") {
        const act = { a: "approve", o: "override", r: "reject" }[k];
        const press = () => document.querySelector<HTMLButtonElement>(`.ctx-panel [data-box="decision"] button[data-act="${act}"]:not(:disabled)`);
        const button = press();
        if (button) button.click();
        else if (chosen) {
          showRef.current(); // the panel is closed: open it, then press once the decision box is there
          requestAnimationFrame(() => press()?.click());
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const count = (k: "All" | InboxKind) => (k === "All" ? open.length : open.filter((r) => r.kind === k).length);

  return (
    <section className="inbox" aria-label="Inbox">
      <header className="inbox-head">
        <h1>Inbox</h1>
        <div className="inbox-chips">
          {CHIPS.map((k) => (
            <button key={k} type="button" aria-pressed={chip === k} onClick={() => { setChip(k); replaceChip(k); }}>{k} <span aria-hidden="true">{count(k)}</span></button>
          ))}
        </div>
      </header>
      {failed && <p className="rv-error" role="alert">Some decisions could not be loaded.</p>}
      <table ref={table} className="inbox-table">
        <thead><tr><th>Kind</th><th>Item</th><th>Company or theme</th><th>Why it waits</th><th>Age</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} data-row={r.key} aria-selected={r.key === chosen?.key} onClick={() => pick(r)}>
              <td><span className="inbox-kind">{r.kind}</span></td>
              <td>{inPanel(r)
                ? <button type="button" className="inbox-pick" onClick={() => pick(r)}>{r.item}</button>
                : <a className="inbox-pick" href={r.href}>{r.item}</a>}</td>
              <td>{r.subject}</td>
              <td>{r.why}</td>
              <td>{age(r.since, now)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {loaded && rows.length === 0 && <p className="inbox-empty">Nothing needs you.</p>}
      {!loaded && <p className="inbox-empty" role="status">Loading…</p>}
    </section>
  );
}
