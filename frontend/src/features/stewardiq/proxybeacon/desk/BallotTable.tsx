import { Fragment, useState } from "react";
import { EvidencePane } from "../../../../components/EvidencePane";
import { Icon } from "../../../../components/Icon";
import { checkReason, checks, DIRECTION, factName, filingSrc, ruleId, ruleName, withFactNames, type VoteRating } from "../reviews";
import type { MeetingFact, MeetingItem, TraceEntry } from "../votes";
import { isAgainst } from "./format";

// The ballot as one table: a line per item with what decided it. The checks behind it open under the line.

/** `pending`: the policy being looked at is still being worked out. */
export type Judgement = { direction: string | null; trace: TraceEntry[]; pending?: boolean };

type Props = {
  items: MeetingItem[]; judged: (item: MeetingItem) => Judgement | null; ratings: Record<string, VoteRating>; facts: MeetingFact[]; names: Map<string, string>;
  rated: string; held: boolean; blind: boolean; canWrite: boolean; decidable: boolean; busy: string | null;
  onDecide: (item: MeetingItem, judged: Judgement, blind: boolean) => void;
  onConfirm: (item: MeetingItem, direction: string) => void;
  onUndo: (item: MeetingItem) => void;
  onDetails: (item: MeetingItem) => void;
  onOpenInFiling: (fact: MeetingFact) => void;
};
type Show = "all" | "against" | "open";

const WORD: Record<string, string> = { ...DIRECTION, refer: "Open" };
/** At a meeting that is over nothing is open any more: an item without a direction is "Not decided". */
const word = (d: string | null | undefined, held = false) => (d ? (held && d === "refer" ? "Not decided" : WORD[d] ?? d) : "–");

// What the engine says a value is, and the opposite of it. A check that fired found what the policy does not want, one that passed what it wants.
const IS: Record<string, string> = { below: "less than", "at or below": "at most", above: "more than", within: "at most", "at or above": "at least" };
const NOT: Record<string, string> = { below: "at least", "at or below": "more than", above: "at most", within: "more than", "at or above": "less than" };

/** What a check found and what the policy asks for, from the engine's reason (`mandates 2 is above the limit 1`). `sum`: how a computed value came about. */
export function measured(t: TraceEntry): { found: string; asked: string; sum?: string } {
  if (t.outcome === "missing") return { found: checkReason(t).replace(/^Missing: (.*)$/, "$1 not found").replace(", this company included", ""), asked: "" };
  const m = t.reason.match(/^(\S+) (-?[\d.,]+) is (within|above|at or above|below|at or below) the limit (-?[\d.,]+)(?: \((.+)\))?$/);
  if (!m || t.result === "for" || t.result === "refer") { const r = checkReason(t); return { found: r.charAt(0).toUpperCase() + r.slice(1), asked: "" }; }
  const unit = m[1].endsWith("_pct") ? "%" : m[1].endsWith("_years") ? " years" : "";
  const other = /^\w+$/.test(m[5] ?? ""); // the limit is another fact, not a sum
  return {
    found: `${m[2]}${unit}`, asked: `${(t.outcome === "passed" ? IS : NOT)[m[3]]} ${m[4]}${unit}${other ? ` (${withFactNames(m[5])})` : ""}`,
    sum: other ? undefined : m[5]?.replace(/,? × 100 = [\d.,-]*\d/, ""),
  };
}

export function BallotTable(p: Props) {
  const state = (i: MeetingItem) => {
    const final = p.ratings[i.item_id]?.direction ?? p.judged(i)?.direction ?? null;
    return isAgainst(final) ? "against" : final === "refer" || final === null ? "open" : "for";
  };
  const [show, setShow] = useState<Show>("all");
  const [open, setOpen] = useState<Set<string>>(() => new Set());
  const pending = p.items.some((i) => p.judged(i)?.pending);
  const hideAll = p.blind && p.items.some((i) => !p.ratings[i.item_id]);
  const count = (s: string) => p.items.filter((i) => state(i) === s).length;
  const shown = hideAll || show === "all" ? p.items : p.items.filter((i) => state(i) === show);
  const toggle = (id: string) => setOpen((was) => { const now = new Set(was); if (!now.delete(id)) now.add(id); return now; });
  return (
    <>
      <div className="bt-bar">
      {!hideAll && (
        <div className="seg" role="group" aria-label="Items shown">
          {([["all", "All", p.items.length], ["against", "Against", count("against")], ["open", p.held ? "Not decided" : "Open", count("open")]] as const).map(([id, label, n]) => (
            <button key={id} type="button" aria-pressed={show === id} onClick={() => setShow(id)}>{label}{pending && id !== "all" ? "" : ` ${n}`}</button>
          ))}
        </div>
      )}
      <p className="pd-quiet">{p.rated}</p>
      </div>
      <table className="bt">
        <thead><tr><th className="bt-no">Item</th><th>Proposal</th><th>What decided it</th><th>Management</th><th>Engine</th><th>Your rating</th><th aria-label="Action" /></tr></thead>
        <tbody>
          {shown.map((i) => <Line key={i.item_id} {...p} item={i} open={open.has(i.item_id)} onToggle={() => toggle(i.item_id)} />)}
          {shown.length === 0 && <tr><td colSpan={7} className="pd-quiet">No item here.</td></tr>}
        </tbody>
      </table>
    </>
  );
}

function Vote({ direction, held }: { direction: string | null | undefined; held: boolean }) {
  return <span className="pd-vote" data-vote={held && direction === "refer" ? "undecided" : direction ?? "none"}>{word(direction, held)}</span>;
}

function Line({ item, open, onToggle, ...p }: Props & { item: MeetingItem; open: boolean; onToggle: () => void }) {
  const rating = p.ratings[item.item_id];
  const j = p.judged(item);
  const hidden = p.blind && !rating;
  const engine = j?.direction ?? null;
  const working = p.busy === item.item_id;
  const hint = p.decidable ? undefined : "Switch to the house policy to decide";
  const rows = j && !hidden ? checks({ trace: j.trace } as never) : [];
  const label = (t: TraceEntry) => p.names.get(ruleId(t)) ?? ruleName(ruleId(t));
  const words = (item.description ?? "").split(" "); // the arrow stays with the last word
  const canConfirm = !rating && !hidden && engine && engine !== "refer";
  return (
    <Fragment>
      <tr className="bt-line" data-item={item.item_id} data-open={open || undefined} onClick={(e) => { if (!(e.target as HTMLElement).closest("button, a")) onToggle(); }}>
        <td className="bt-no">{item.item_number}</td>
        <td className="bt-name"><button type="button" className="pd-pick" aria-expanded={open} onClick={onToggle}>{words.slice(0, -1).join(" ")} <span>{words.at(-1)}<Icon name="Deeper" /></span></button><span className="bt-mgmt">Management: {word(item.management_recommendation)}</span></td>
        <td className="bt-why">{hidden ? <span className="pd-quiet">Shown after your rating</span> : !j ? <span className="pd-quiet">Not evaluated</span> : j.pending ? <span className="pd-quiet loading">Checking…</span> : <Why rows={rows} label={label} />}</td>
        <td data-l="Management">{word(item.management_recommendation)}</td>
        <td data-l="Engine">{hidden || !j ? <span className="pd-quiet">–</span> : <Vote direction={engine} held={p.held} />}</td>
        <td data-l="Your rating">{rating ? <Vote direction={rating.direction} held={p.held} /> : <span className="pd-quiet">–</span>}</td>
        <td className="bt-do dk-do">
          {p.canWrite && j && (rating
            ? <button type="button" className="secondary" disabled={working} title="Remove my rating" onClick={() => p.onUndo(item)}>Undo</button>
            : canConfirm
              ? <button type="button" className="secondary" disabled={!p.decidable || working} title={hint} aria-busy={working} onClick={() => p.onConfirm(item, engine)}>Confirm</button>
              : <button type="button" className="secondary" disabled={!p.decidable || working} title={hint} onClick={() => p.onDecide(item, j, hidden)}>Decide</button>)}
        </td>
      </tr>
      {open && (
        <tr className="bt-more"><td /><td colSpan={6}>
          {rating?.confirmed && <p>Confirmed by {rating.by}.</p>}
          {rating && !rating.confirmed && <p>Corrected to <b>{word(rating.direction)}</b> by {rating.by}: {rating.reason}</p>}
          {rows.length > 0 && <Checks rows={rows} label={label} facts={p.facts} onOpenInFiling={p.onOpenInFiling} />}
          {!hidden && j && !j.pending && rows.length === 0 && <p className="pd-quiet">No rule of the policy checks this item.</p>}
          <div className="bt-acts dk-do">
            {p.canWrite && j && !hidden && (canConfirm || rating) && <button type="button" className="secondary" disabled={!p.decidable || working} title={hint} onClick={() => p.onDecide(item, j, hidden)}><Icon name="Edit" />Override</button>}
            {j && <button type="button" className="secondary" onClick={() => p.onDetails(item)}><Icon name="Document" />Facts and sources</button>}
          </div>
        </td></tr>
      )}
    </Fragment>
  );
}

/** The reason in one line: the rules that speak against it, else what is missing, else that all checks passed. */
function Why({ rows, label }: { rows: TraceEntry[]; label: (t: TraceEntry) => string }) {
  const say = (t: TraceEntry) => { const m = measured(t); return m.asked ? `${label(t)}: ${m.found}, ${m.asked.replace("at most", "limit").replace("at least", "minimum").replace(/^(more|less) than/, "must be $1 than")}` : t.outcome === "missing" ? m.found : `${label(t)}: ${m.found}`; };
  const fired = rows.filter((t) => t.outcome === "fired");
  const missing = rows.filter((t) => t.outcome === "missing");
  if (fired.length > 0) return <>{fired.map(say).join(". ")}</>;
  if (missing.length > 0) return <span className="bt-missing">{missing.length === 1 ? say(missing[0]) : `${missing.length} values not found: ${missing.flatMap((t) => t.reason.match(/^\w+/) ?? []).map((k) => factName(k).replace(", this company included", "").toLowerCase()).join(", ")}`}</span>;
  if (rows.length === 0) return <span className="pd-quiet">No check</span>;
  return <span className="pd-quiet">{rows.length === 1 ? "1 check passed" : `${rows.length} checks passed`}</span>;
}

const RESULT: Record<string, string> = { for: "Speaks for it", refer: "Needs your decision", fired: "Against policy", passed: "Passed", missing: "Not checked", excepted: "Exception", undisclosed: "Not disclosed" };

function Checks({ rows, label, facts, onOpenInFiling }: { rows: TraceEntry[]; label: (t: TraceEntry) => string; facts: MeetingFact[]; onOpenInFiling: (f: MeetingFact) => void }) {
  const [quote, setQuote] = useState<string | null>(null);
  return (
    <table className="bt-checks">
      <thead><tr><th>Check</th><th>Found</th><th>Policy asks</th><th>Result</th><th>Source</th></tr></thead>
      <tbody>
        {rows.map((t) => {
          const id = ruleId(t);
          const outcome = t.outcome === "fired" && (t.result === "for" || t.result === "refer") ? t.result : t.outcome; // not every rule speaks against an item
          const m = measured(t);
          const quoted = facts.filter((f) => t.fact_ids.includes(f.fact_id) && f.quote);
          const fact = quoted.find((f) => t.reason.startsWith(`${f.fact_key} `)) ?? quoted[0]; // the measured value first
          return (
            <Fragment key={id}>
              <tr data-outcome={outcome}>
                <td>{label(t)}</td><td>{m.found}{m.sum && <small>{m.sum}</small>}</td><td data-none={!m.asked || undefined}>{m.asked || "–"}</td>
                <td><span className="bt-result">{RESULT[outcome] ?? outcome}</span></td>
                <td>{fact?.page != null ? <button type="button" className="link-button" aria-expanded={quote === id} onClick={() => setQuote(quote === id ? null : id)}>Page {fact.page}</button> : "–"}</td>
              </tr>
              {fact && quote === id && (
                <tr className="bt-quote"><td colSpan={5}><EvidencePane sources={[{ title: factName(fact.fact_key), src: filingSrc(fact.document_id), page: fact.page, quote: fact.quote! }]} value={fact.value_num} />{fact.document_id && <button type="button" className="link-button" onClick={() => onOpenInFiling(fact)}>Open in the filing</button>}</td></tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
