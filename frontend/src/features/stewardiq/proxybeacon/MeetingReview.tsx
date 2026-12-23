import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { Analysis } from "./Analysis";
import { GapSearch } from "./GapSearch";
import { policiesApi } from "./policies";
import { newDraft, RatingDock, type Draft } from "./RatingDock";
import {
  checkReason, checkResult, checks, DIRECTION, factName, factText, itemFacts, mainReason, missingFacts, nItems, readBlind, reviewKeys, reviewsApi, ruleId, ruleName, writeBlind,
  type Reviews, type VoteRating,
} from "./reviews";
import { SourceDocument } from "./SourceDocument";
import { dateText, errorDetail, voteKeys, votesApi, type MeetingDetail, type MeetingFact, type MeetingItem } from "./votes";
import { VoteWord } from "./VoteWord";

const FEW = 4; // missing facts shown before "Show … more"

/** One meeting: its agenda, the research and recommendation of the picked item with the own rating, and the source document. */
export function MeetingReview({ meetingId, itemId, onItem, onClose }: { meetingId: string; itemId: string | null; onItem: (id: string) => void; onClose: () => void }) {
  const meeting = useQuery({ queryKey: voteKeys.meeting(meetingId), queryFn: () => votesApi.meeting(meetingId) });
  const reviews = useQuery({ queryKey: reviewKeys.reviews(meetingId), queryFn: () => reviewsApi.reviews(meetingId) });
  const [blind, setBlind] = useState(readBlind);
  const chosen = useRef(false); // a person chose an item, rather than opened the meeting
  const choose = (id: string) => { chosen.current = true; onItem(id); };
  const failed = meeting.error ?? reviews.error;
  if (failed) {
    return <Unavailable onClose={onClose}><p role="alert">The meeting could not be loaded: {errorDetail(failed)}</p></Unavailable>;
  }
  if (!meeting.data || !reviews.data) return <Unavailable onClose={onClose}><p className="loading">Loading the meeting…</p></Unavailable>;
  const { items } = meeting.data;
  const item = items.find((i) => i.item_id === itemId) ?? items[0];
  if (!item) return <Unavailable onClose={onClose}><p>This meeting has no agenda items.</p></Unavailable>;
  const next = items[items.indexOf(item) + 1];
  const rated = items.filter((i) => reviews.data.ratings[i.item_id]).length;
  return (
    <>
      <div className="pd-bar">
        <button type="button" className="secondary" onClick={onClose}>All meetings</button>
        <strong className="pd-company">{meeting.data.company_name ?? meetingId}</strong>
        {meeting.data.meeting_date && <span className="pd-quiet">{dateText(meeting.data.meeting_date)}</span>}
        <label className="pd-blind"><input type="checkbox" checked={blind} onChange={(e) => { setBlind(e.target.checked); writeBlind(e.target.checked); }} /> Hide the recommendation until I have rated</label>
        <span className="pd-quiet">{rated} of {items.length} checked</span>
      </div>
      <Item
        key={item.item_id} meeting={meeting.data} item={item} reviews={reviews.data} blind={blind} chosen={chosen}
        agenda={<Agenda items={items} reviews={reviews.data} open={item.item_id} blind={blind} onItem={choose} />}
        onNext={next ? () => choose(next.item_id) : null} onClose={onClose}
      />
    </>
  );
}

/** On a phone the item stands below the whole agenda: bring it into view. Beside the agenda it is visible already. */
function showIfStacked(main: HTMLElement | null) {
  const agenda = main?.previousElementSibling;
  if (main && agenda && main.getBoundingClientRect().left === agenda.getBoundingClientRect().left) main.scrollIntoView?.();
}

function Unavailable({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return <><div className="pd-bar"><button type="button" className="secondary" onClick={onClose}>All meetings</button></div><div className="pd-state">{children}</div></>;
}

function Agenda({ items, reviews, open, blind, onItem }: { items: MeetingItem[]; reviews: Reviews; open: string; blind: boolean; onItem: (id: string) => void }) {
  const { shown, search } = useListSearch(items, (i) => `${i.item_number} ${i.description}`, "Search agenda");
  return (
    <section className="pd-side" aria-label="Agenda">
      <h2>Agenda</h2>
      <p className="pd-note">{nItems(items.length)}</p>
      {search}
      <ul className="pd-agenda">
        {shown.map((i) => {
          const rating = reviews.ratings[i.item_id];
          return (
            <li key={i.item_id}>
              <button type="button" aria-current={i.item_id === open ? "true" : undefined} onClick={() => onItem(i.item_id)}>
                <span className="pd-no">{i.item_number}</span>
                <span>{i.description}</span>
                <span className="pd-state-line">
                  {blind && !rating ? <span className="pd-quiet">Hidden</span> : <VoteWord direction={rating?.direction ?? i.recommendation?.policy_direction} />}
                  <span>{rating ? (rating.confirmed ? "Confirmed" : "Corrected") : ""}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Item({ meeting, item, reviews, blind, chosen, agenda, onNext, onClose }: {
  meeting: MeetingDetail; item: MeetingItem; reviews: Reviews; blind: boolean; chosen: RefObject<boolean>; agenda: ReactNode; onNext: (() => void) | null; onClose: () => void;
}) {
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  const facts = itemFacts(meeting, item);
  const missing = missingFacts(item.recommendation);
  const rating = reviews.ratings[item.item_id];
  const [picked, setPicked] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const main = useRef<HTMLElement>(null);
  useEffect(() => { if (chosen.current) showIfStacked(main.current); }, [chosen]);
  const fact = facts.find((f) => f.fact_id === picked) ?? facts.find((f) => f.document_id) ?? null;
  const correct = (from: Partial<Draft>) => { if (!rating) setDraft({ ...newDraft(blind), ...from }); };
  return (
    <div className="pd-cols">
      {agenda}
      <section ref={main} className="pd-main" aria-label="Item">
        <div className="pd-part">
          <h2 className="pd-item">{item.description}</h2>
          <p className="pd-note">Item {item.item_number}{item.management_recommendation ? `, management recommends ${DIRECTION[item.management_recommendation] ?? item.management_recommendation}` : ""}</p>
        </div>
        <div className="pd-part">
          <h3>Research</h3>
          <p className="pd-note">Facts from Argus. Pick one to read its source, then confirm it or mark it as wrong.</p>
          <FactTable
            meetingId={meeting.meeting_id} facts={facts} missing={missing} checked={reviews.fact_checks} picked={fact?.fact_id ?? null} canWrite={canWrite} onPick={setPicked}
            onWrong={(f) => correct({ ...(blind || !item.recommendation ? {} : { direction: item.recommendation.policy_direction as Draft["direction"] }), cause: "fact_wrong", subject: f.fact_id })}
            onReport={rating ? null : (key) => correct({ cause: "fact_missing", subject: key })}
          />
          <GapSearch meeting={meeting} canWrite={canWrite} label={factName} unread="Check by hand" />
        </div>
        <div className="pd-part"><h3>Recommendation</h3><Recommended meeting={meeting} item={item} others={reviews.others[item.item_id]} hidden={blind && !rating} canWrite={canWrite} /></div>
        {(!blind || rating) && <Analysis itemId={item.item_id} canWrite={canWrite} />}
        <RatingDock
          meetingId={meeting.meeting_id} item={item} facts={facts} missing={missing} rating={rating as VoteRating | undefined} blind={blind} canWrite={canWrite} signedIn={me != null}
          draft={draft} onDraft={setDraft} onNext={onNext} onClose={onClose}
        />
      </section>
      <SourceDocument fact={fact} />
    </div>
  );
}

function FactTable({ meetingId, facts, missing, checked, picked, canWrite, onPick, onWrong, onReport }: {
  meetingId: string; facts: MeetingFact[]; missing: string[]; checked: Reviews["fact_checks"]; picked: string | null; canWrite: boolean;
  onPick: (id: string) => void; onWrong: (fact: MeetingFact) => void; onReport: ((key: string) => void) | null;
}) {
  const qc = useQueryClient();
  const [all, setAll] = useState(false);
  const check = useMutation({
    mutationFn: ({ id, verdict }: { id: string; verdict: "right" | "wrong" | null }) => reviewsApi.checkFact(id, verdict),
    onSuccess: () => qc.invalidateQueries({ queryKey: reviewKeys.reviews(meetingId) }),
  });
  const judge = (f: MeetingFact, verdict: "right" | "wrong") => {
    const now = checked[f.fact_id]?.verdict === verdict ? null : verdict;
    onPick(f.fact_id);
    check.mutate({ id: f.fact_id, verdict: now });
    if (now === "wrong") onWrong(f);
  };
  if (facts.length + missing.length === 0) return <p className="pd-quiet">Argus has no facts for this item, and no rule asked for one.</p>;
  return (
    <>
      <table className="pd-table">
        <thead><tr><th>Fact</th><th>Value</th><th className="pd-n">Page</th>{canWrite && <th>Check</th>}</tr></thead>
        <tbody>
          {facts.map((f) => (
            <tr key={f.fact_id} data-row aria-selected={f.fact_id === picked} onClick={() => onPick(f.fact_id)}>
              <td><button type="button" className="pd-pick">{factName(f.fact_key)}</button></td>
              <td>{factText(f)}{!f.grounded && <span className="pd-quiet"> {checked[f.fact_id]?.verdict === "wrong" ? "Not used: marked as wrong" : "Not used: the quote was not confirmed"}</span>}</td>
              <td className="pd-n">{f.page ?? "–"}</td>
              {canWrite && (
                <td className="pd-verdict" onClick={(e) => e.stopPropagation()}>
                  <button type="button" className="secondary" aria-pressed={checked[f.fact_id]?.verdict === "right"} disabled={check.isPending} aria-busy={check.isPending} onClick={() => judge(f, "right")}>Right</button>
                  <button type="button" className="secondary" aria-pressed={checked[f.fact_id]?.verdict === "wrong"} disabled={check.isPending} aria-busy={check.isPending} onClick={() => judge(f, "wrong")}>Wrong</button>
                </td>
              )}
            </tr>
          ))}
          {missing.slice(0, all ? undefined : FEW).map((key) => (
            <tr key={key}>
              <td>{factName(key)}</td>
              <td className="pd-need">Missing</td>
              <td className="pd-n">–</td>
              {canWrite && <td className="pd-verdict">{onReport && <button type="button" className="secondary" aria-label={`Report ${factName(key)}`} onClick={() => onReport(key)}>Report</button>}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      {check.isError && <p className="error-text" role="alert">{errorDetail(check.error)}</p>}
      {missing.length > FEW && !all && <button type="button" className="link-button" onClick={() => setAll(true)}>Show {missing.length - FEW} more missing facts</button>}
    </>
  );
}

function Recommended({ meeting, item, others, hidden, canWrite }: { meeting: MeetingDetail; item: MeetingItem; others: Reviews["others"][string] | undefined; hidden: boolean; canWrite: boolean }) {
  const rec = item.recommendation;
  if (hidden) return <p className="pd-note">Hidden, so that you rate independently. It appears as soon as you save your own rating.</p>;
  if (!rec) return <NotEvaluated meetingId={meeting.meeting_id} canWrite={canWrite} />;
  const reason = mainReason(rec);
  const earlier = Object.entries(others?.earlier ?? {}).sort(([a], [b]) => b.localeCompare(a)).map(([year, vote]) => `${year}: ${DIRECTION[vote] ?? vote}`).join(", ");
  const providers = Object.entries(others?.providers ?? {});
  return (
    <>
      <p className="pd-note">What each source says on this item.{reason && ` Reason: ${reason}.`}</p>
      <table className="pd-table">
        <thead><tr><th>Source</th><th>Recommendation</th><th>Note</th></tr></thead>
        <tbody>
          <tr><td>House policy (active)</td><td><VoteWord direction={rec.policy_direction} /></td><td className="pd-quiet">Version {rec.policy_version}, used for the recommendation</td></tr>
          {providers.map(([name, vote]) => <tr key={name}><td>Voting provider</td><td><VoteWord direction={vote} /></td><td className="pd-quiet">{name}</td></tr>)}
          {providers.length === 0 && <tr><td>Voting provider</td><td className="pd-quiet">No recommendation loaded</td><td>{canWrite && <LoadProvider />}</td></tr>}
          <tr><td>Our vote</td><td><VoteWord direction={others?.own} /></td><td className="pd-quiet">{others?.own ? "Cast in the voting platform." : "No own vote on this item."} {earlier}</td></tr>
        </tbody>
      </table>
      <h3>What the house policy checked</h3>
      <ChecksTable item={item} />
    </>
  );
}

/** Loads a voting provider's file; its recommendations then stand on every item they match. */
function LoadProvider() {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const load = useMutation({ mutationFn: policiesApi.loadProvider, onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  return (
    <>
      <input
        ref={input} type="file" accept=".csv" className="visually-hidden" aria-label="Provider file" tabIndex={-1}
        onChange={(e) => { const file = e.target.files?.[0]; if (file) load.mutate(file); e.target.value = ""; }}
      />
      <button type="button" className="secondary" disabled={load.isPending} aria-busy={load.isPending} onClick={() => input.current?.click()}>Load provider file</button>
      {load.isSuccess && <span className="pd-quiet pd-line" role="status">{load.data}. This item is not in the file.</span>}
      {load.isError && <span className="error-text pd-line" role="alert">{errorDetail(load.error)}</span>}
    </>
  );
}

function ChecksTable({ item }: { item: MeetingItem }) {
  const rows = checks(item.recommendation!);
  if (rows.length === 0) return <p className="pd-quiet">No rule of the house policy applies to this item.</p>;
  return (
    <table className="pd-table">
      <thead><tr><th>Rule</th><th>Result</th><th>Why</th></tr></thead>
      <tbody>
        {rows.map((t) => (
          <tr key={ruleId(t)}><td>{ruleName(ruleId(t))}</td><td className={t.outcome === "missing" ? "pd-need" : undefined}>{checkResult(t)}</td><td className="pd-quiet">{checkReason(t)}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

/** Facts without a recommendation: the house policy has not looked at the meeting yet. */
function NotEvaluated({ meetingId, canWrite }: { meetingId: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const evaluate = useMutation({ mutationFn: () => votesApi.evaluate(meetingId), onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  return (
    <>
      <p className="pd-note">The house policy has not looked at this meeting yet.</p>
      {canWrite && <button type="button" className="secondary" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate the meeting</button>}
      {evaluate.isError && <p className="error-text" role="alert">{errorDetail(evaluate.error)}</p>}
    </>
  );
}
