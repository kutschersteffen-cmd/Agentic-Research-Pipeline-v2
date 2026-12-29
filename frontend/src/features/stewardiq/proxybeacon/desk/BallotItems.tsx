import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import type { IconName } from "../../../../lib/icons";
import { checkReason, checks, DIRECTION, ruleId, ruleName, type VoteRating } from "../reviews";
import { errorDetail, votesApi, type MeetingFact, type MeetingItem, type TraceEntry } from "../votes";

// The ballot items of a meeting with the rules engine trace: what the engine says, what is final, and one box per rule that decided.

export type Judgement = { direction: string | null; trace: TraceEntry[] };

const KIND_ICON: Record<string, IconName> = { director_election: "Person", auditor_ratification: "Auditor", say_on_pay: "Finance" };
const CAPS: Record<string, string> = { refer: "OPEN", do_not_vote: "NOT VOTED", one_year: "ONE YEAR" };
export const caps = (direction: string | null | undefined): string => (direction ? CAPS[direction] ?? direction.toUpperCase() : "–");

function Badge({ direction, person }: { direction: string | null; person?: VoteRating }) {
  return (
    <span className="dk-badge" data-vote={direction ?? "none"} data-person={person ? "yes" : undefined} title={person ? `${person.confirmed ? "Confirmed" : "Corrected"} by ${person.by}` : undefined}>
      {caps(direction)}
    </span>
  );
}

type Actions = {
  canWrite: boolean; decidable: boolean;
  onDecide: (item: MeetingItem, judged: Judgement, blind: boolean) => void;
  onConfirm: (item: MeetingItem, direction: string) => void;
  onUndo: (item: MeetingItem) => void;
  onDetails: (item: MeetingItem) => void;
  onOpenInFiling: (fact: MeetingFact) => void;
  busy: string | null;
};

type Props = Actions & {
  ticker: string; items: MeetingItem[]; judged: (item: MeetingItem) => Judgement | null; ratings: Record<string, VoteRating>; facts: MeetingFact[];
  names: Map<string, string>; blind: boolean;
};

export function BallotItems(p: Props) {
  return (
    <ol className="dk-items">
      {p.items.map((item) => <Item key={item.item_id} {...p} item={item} rating={p.ratings[item.item_id]} judgement={p.judged(item)} />)}
    </ol>
  );
}

function Item({ item, rating, judgement, ticker, facts, names, blind, canWrite, decidable, busy, onDecide, onConfirm, onUndo, onDetails, onOpenInFiling }: Props & { item: MeetingItem; rating: VoteRating | undefined; judgement: Judgement | null }) {
  const hidden = blind && !rating;
  const engine = judgement?.direction ?? null;
  const final = rating?.direction ?? engine;
  const open = hidden || final === "refer" || final === null;
  const working = busy === item.item_id;
  const hint = decidable ? undefined : "Switch to the house policy to decide";
  return (
    <li className="dk-item" data-item={item.item_id}>
      <div className="dk-item-row">
        <span className="dk-kind" aria-hidden="true"><Icon name={KIND_ICON[item.kind] ?? "Vote"} /></span>
        <div className="dk-item-main">
          <div className="dk-item-meta">
            <span className="dk-mono">{ticker ? `${ticker}-` : ""}{item.item_number}</span>
            {item.management_recommendation && <span className="pd-quiet">Mgmt: <b>{DIRECTION[item.management_recommendation] ?? item.management_recommendation}</b></span>}
          </div>
          <h3>{item.description}</h3>
        </div>
        <div className="dk-item-votes">
          {!hidden && judgement && (
            <>
              <span className="dk-vote"><span className="pd-quiet">Engine</span><Badge direction={engine} /></span>
              <span className="dk-vote"><span className="pd-quiet">Final</span><Badge direction={final} person={rating} /></span>
            </>
          )}
          {!judgement && <span className="pd-quiet">Not evaluated</span>}
          {canWrite && judgement && (
            <span className="dk-do">
              <button type="button" className="secondary" disabled={!decidable || working} title={hint} onClick={() => onDecide(item, judgement, hidden)}>
                <Icon name="Edit" />{open && !rating ? "Decide" : "Override"}
              </button>
              {!rating && !hidden && engine && engine !== "refer" && (
                <button type="button" className="secondary" disabled={!decidable || working} title={hint} aria-busy={working} onClick={() => onConfirm(item, engine)}><Icon name="Approve" />Confirm</button>
              )}
              {rating && <button type="button" className="secondary dk-icon" disabled={working} aria-label="Undo rating" title="Remove my rating" onClick={() => onUndo(item)}><Icon name="Undo" /></button>}
            </span>
          )}
          {judgement && (
            <button type="button" className="secondary" aria-label={`Details of item ${item.item_number}`} onClick={() => onDetails(item)}>Details</button>
          )}
        </div>
      </div>
      {rating && <Banner rating={rating} />}
      {!hidden && judgement && <Rules trace={judgement.trace} facts={facts} names={names} itemId={item.item_id} onOpenInFiling={onOpenInFiling} />}
    </li>
  );
}

/** What a person did to the engine's direction, in amber: a rating that differs is a correction, one that agrees a confirmation. */
function Banner({ rating }: { rating: VoteRating }) {
  return (
    <p className="dk-banner">
      {rating.confirmed ? <><b>Confirmed</b> by {rating.by}.</> : <><b>Corrected to {caps(rating.direction)}</b> by {rating.by}: {rating.reason}</>}
    </p>
  );
}

function useEvaluate(meetingId: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: () => votesApi.evaluate(meetingId), onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
}

/** The open recommendations an earlier version of the house policy gave: they stay until a person evaluates the meeting again. */
export function EarlierVersion({ items, version, meetingId, canWrite }: { items: MeetingItem[]; version: number; meetingId: string; canWrite: boolean }) {
  const evaluate = useEvaluate(meetingId);
  const old = items.filter(({ recommendation: r }) => r && (r.status === "evaluated" || r.status === "refer") && r.policy_version !== version).length;
  if (old === 0) return null;
  return (
    <div className="pd-note" role="status">
      <p>{old === 1 ? "1 recommendation comes" : `${old} recommendations come`} from an earlier version of the house policy.</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate again</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </div>
  );
}

/** The house policy looks at a whole meeting at once, so the button stands once above the items, not on each of them. */
export function Unevaluated({ open, all, meetingId, canWrite }: { open: number; all: number; meetingId: string; canWrite: boolean }) {
  const evaluate = useEvaluate(meetingId);
  if (open === 0) return null;
  return (
    <div className="pd-note" role="status">
      <p>{open === all ? "The house policy has not looked at this meeting yet." : `The house policy has not looked at ${open} of ${all} items yet.`}</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate the meeting</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </div>
  );
}

const TONE: Record<string, string> = { fired: "fail", passed: "pass" };

/** One box per rule that fired or passed, with its quote, and one for the rules that could not be checked. */
function Rules({ trace, facts, names, itemId, onOpenInFiling }: { trace: TraceEntry[]; facts: MeetingFact[]; names: Map<string, string>; itemId: string; onOpenInFiling: (f: MeetingFact) => void }) {
  const rows = checks({ trace } as never);
  const missing = rows.filter((t) => t.outcome === "missing");
  const shown = rows.filter((t) => t.outcome !== "missing");
  if (rows.length === 0) return null;
  return (
    <div className="dk-rules">
      {shown.map((t) => <RuleBox key={ruleId(t)} t={t} facts={facts} label={names.get(ruleId(t)) ?? ruleName(ruleId(t))} itemId={itemId} onOpenInFiling={onOpenInFiling} />)}
      {missing.length > 0 && <Unchecked missing={missing} names={names} />}
    </div>
  );
}

function RuleBox({ t, facts, label, itemId, onOpenInFiling }: { t: TraceEntry; facts: MeetingFact[]; label: string; itemId: string; onOpenInFiling: (f: MeetingFact) => void }) {
  const [quote, setQuote] = useState(false);
  const fact = facts.find((f) => t.fact_ids.includes(f.fact_id) && f.quote);
  return (
    <div className="dk-rule" data-box="card" data-tone={TONE[t.outcome] ?? "neutral"} data-rule={`${itemId}:${ruleId(t)}`}>
      <Icon name={t.outcome === "fired" ? "Failed" : t.outcome === "passed" ? "Done" : "Info"} />
      <div>
        <div className="dk-rule-label">{label}</div>
        <div className="pd-quiet">
          {checkReason(t)}
          {fact && fact.page != null && <> <button type="button" className="link-button" aria-expanded={quote} onClick={() => setQuote(!quote)}>Page {fact.page}</button></>}
        </div>
        {fact && quote && (
          <p className="dk-quote">
            <mark>{fact.quote}</mark>
            {fact.document_id && <button type="button" className="link-button" onClick={() => onOpenInFiling(fact)}>Open in the filing</button>}
          </p>
        )}
      </div>
    </div>
  );
}

function Unchecked({ missing, names }: { missing: TraceEntry[]; names: Map<string, string> }) {
  const [open, setOpen] = useState(false);
  const one = missing.length === 1;
  const label = (t: TraceEntry) => names.get(ruleId(t)) ?? ruleName(ruleId(t));
  return (
    <div className="dk-rule dk-unchecked" data-box="card" data-tone="warn" data-open={open || undefined}>
      <Icon name="Alert" />
      <div>
        <div className="dk-rule-label">{one ? "One rule not checked" : `${missing.length} rules not checked`}</div>
        <div className="pd-quiet">
          {one ? `${label(missing[0])}. ${checkReason(missing[0])}.` : "Required values are missing."}
          {!one && <> <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}</button></>}
        </div>
        {open && <ul className="dk-unchecked-list">{missing.map((t) => <li key={ruleId(t)}><b>{label(t)}:</b> {checkReason(t)}</li>)}</ul>}
      </div>
    </div>
  );
}
